"""YouTube Music client over InnerTube, the private API the official apps use.

This is the same approach as the open-source GitHub clients InnerTune,
Metrolist and ViMusic: browse/search/next requests impersonate the
YouTube Music web client (WEB_REMIX) and return live catalogue data, so
nobody adds songs by hand. Audio streams are resolved with yt-dlp, which
tracks YouTube's player changes (signature deciphering, client rotation).

Requests go to www.youtube.com with the WEB_REMIX context, which returns
music results and stays reachable on networks where music.youtube.com is
blocked; music.youtube.com is tried as a fallback host.
"""
import os
import re
import time

import requests
from django.conf import settings
from django.core.cache import cache

HOSTS = ["www.youtube.com", "music.youtube.com"]
TIMEOUT = 12
_DURATION_RE = re.compile(r"^\d{1,2}:\d{2}(:\d{2})?$")


class InnerTubeError(RuntimeError):
    pass


def enabled():
    return getattr(settings, "WAVE_YT_LIVE", True)


def _context():
    return {
        "context": {
            "client": {
                "clientName": "WEB_REMIX",
                "clientVersion": "1.20241218.01.00",
                "hl": "en",
                "gl": os.environ.get("WAVE_YT_GL", "IN"),
            }
        }
    }


def _post(endpoint, body, cache_key=None, cache_ttl=600):
    if cache_key:
        hit = cache.get(cache_key)
        if hit is not None:
            return hit
    payload = {**_context(), **body}
    last_exc = None
    for host in HOSTS:
        try:
            resp = requests.post(
                f"https://{host}/youtubei/v1/{endpoint}?prettyPrint=false",
                json=payload,
                timeout=TIMEOUT,
                headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"},
            )
            resp.raise_for_status()
            data = resp.json()
            if cache_key:
                cache.set(cache_key, data, cache_ttl)
            return data
        except Exception as exc:  # try next host
            last_exc = exc
    raise InnerTubeError(f"YouTube Music unreachable: {last_exc}")


# ---------- parsing helpers ----------

def _runs_text(runs):
    return "".join(r.get("text", "") for r in runs or [])


def _walk(node, key):
    """Yield every dict value stored under `key` anywhere in the tree."""
    if isinstance(node, dict):
        for k, v in node.items():
            if k == key:
                yield v
            yield from _walk(v, key)
    elif isinstance(node, list):
        for item in node:
            yield from _walk(item, key)


def _thumbnail(node):
    best, best_w = "", -1
    for thumbs in _walk(node, "thumbnails"):
        if isinstance(thumbs, list):
            for t in thumbs:
                if isinstance(t, dict) and t.get("url") and t.get("width", 0) > best_w:
                    best, best_w = t["url"], t.get("width", 0)
    return best


def _endpoint_info(endpoint):
    """Return (kind, id, params) for a navigation endpoint."""
    if not isinstance(endpoint, dict):
        return "", "", ""
    watch = endpoint.get("watchEndpoint")
    if watch and watch.get("videoId"):
        return "video", watch["videoId"], ""
    browse = endpoint.get("browseEndpoint")
    if browse and browse.get("browseId"):
        page_type = (
            browse.get("browseEndpointContextSupportedConfigs", {})
            .get("browseEndpointContextMusicConfig", {})
            .get("pageType", "")
        )
        kind = {
            "MUSIC_PAGE_TYPE_ALBUM": "album",
            "MUSIC_PAGE_TYPE_PLAYLIST": "playlist",
            "MUSIC_PAGE_TYPE_ARTIST": "artist",
            "MUSIC_PAGE_TYPE_USER_CHANNEL": "artist",
        }.get(page_type, "")
        if not kind:
            bid = browse["browseId"]
            if bid.startswith("MPREb"):
                kind = "album"
            elif bid.startswith(("VL", "PL", "RDCLAK", "OLAK")):
                kind = "playlist"
            elif bid.startswith("UC"):
                kind = "artist"
            else:
                kind = "browse"
        return kind, browse["browseId"], browse.get("params", "")
    return "", "", ""


def _parse_subtitle_runs(runs):
    artists, artist_id, duration, kind_hint = [], "", "", ""
    for run in runs or []:
        text = (run.get("text") or "").strip()
        kind, bid, _params = _endpoint_info(run.get("navigationEndpoint"))
        if kind == "artist" and text:
            artists.append(text)
            artist_id = artist_id or bid
        elif _DURATION_RE.match(text):
            duration = text
        elif text in ("Song", "Video", "Album", "Playlist", "Artist", "Single", "EP", "Profile"):
            kind_hint = text.lower()
    return artists, artist_id, duration, kind_hint


def _parse_item(renderer):
    """Normalize one musicResponsiveListItemRenderer / musicTwoRowItemRenderer."""
    item = {
        "video_id": "", "browse_id": "", "params": "", "kind": "", "title": "",
        "artist": "", "artist_id": "", "duration_text": "", "duration_seconds": 210,
        "thumbnail": "", "subtitle": "",
    }
    if "musicResponsiveListItemRenderer" in renderer:
        r = renderer["musicResponsiveListItemRenderer"]
        cols = r.get("flexColumns", [])
        if cols:
            runs = cols[0].get("musicResponsiveListItemFlexColumnRenderer", {}).get("text", {}).get("runs", [])
            item["title"] = _runs_text(runs)
            for run in runs:
                kind, bid, params = _endpoint_info(run.get("navigationEndpoint"))
                if kind == "video":
                    item["video_id"] = bid
                elif bid:
                    item["kind"], item["browse_id"], item["params"] = kind, bid, params
        if len(cols) > 1:
            runs = cols[1].get("musicResponsiveListItemFlexColumnRenderer", {}).get("text", {}).get("runs", [])
            item["subtitle"] = _runs_text(runs)
            artists, artist_id, duration, hint = _parse_subtitle_runs(runs)
            item["artist"] = ", ".join(artists)
            item["artist_id"] = artist_id
            item["duration_text"] = duration
            if hint and not item["kind"]:
                item["kind"] = hint
        fixed = r.get("fixedColumns", [])
        if fixed and not item["duration_text"]:
            runs = fixed[0].get("musicResponsiveListItemFixedColumnRenderer", {}).get("text", {}).get("runs", [])
            text = _runs_text(runs).strip()
            if _DURATION_RE.match(text):
                item["duration_text"] = text
        if not item["video_id"] and not item["browse_id"]:
            kind, bid, params = _endpoint_info(r.get("navigationEndpoint"))
            if kind == "video":
                item["video_id"] = bid
            elif bid:
                item["kind"], item["browse_id"], item["params"] = kind, bid, params
        overlay = r.get("overlay", {}).get("musicItemThumbnailOverlayRenderer", {})
        play = overlay.get("content", {}).get("musicPlayButtonRenderer", {})
        kind, bid, _params = _endpoint_info(play.get("playNavigationEndpoint"))
        if kind == "video" and not item["browse_id"]:
            item["video_id"] = item["video_id"] or bid
    elif "musicTwoRowItemRenderer" in renderer:
        r = renderer["musicTwoRowItemRenderer"]
        item["title"] = _runs_text(r.get("title", {}).get("runs", []))
        runs = r.get("subtitle", {}).get("runs", [])
        item["subtitle"] = _runs_text(runs)
        artists, artist_id, duration, hint = _parse_subtitle_runs(runs)
        item["artist"] = ", ".join(artists)
        item["artist_id"] = artist_id
        item["duration_text"] = duration
        kind, bid, params = _endpoint_info(r.get("navigationEndpoint"))
        if not bid:
            for run in r.get("title", {}).get("runs", []):
                kind, bid, params = _endpoint_info(run.get("navigationEndpoint"))
                if bid:
                    break
        if kind == "video":
            item["video_id"] = bid
        elif bid:
            item["kind"], item["browse_id"], item["params"] = kind, bid, params
        overlay = r.get("overlay", {}).get("musicItemThumbnailOverlayRenderer", {})
        play = overlay.get("content", {}).get("musicPlayButtonRenderer", {})
        kind, bid, _params = _endpoint_info(play.get("playNavigationEndpoint"))
        if kind == "video" and not item["video_id"]:
            item["video_id"] = bid
            item["browse_id"] = ""
        if hint and not item["kind"]:
            item["kind"] = hint
        if not item["artist"] and item["subtitle"]:
            first = item["subtitle"].split("•")[0].strip()
            if first and first.lower() not in ("song", "video", "album", "playlist", "single", "ep"):
                item["artist"] = first
    else:
        return None
    if item["video_id"] and not item["kind"]:
        item["kind"] = "song"
    if item["duration_text"]:
        parts = [int(p) for p in item["duration_text"].split(":")]
        item["duration_seconds"] = parts[0] * 60 + parts[1] if len(parts) == 2 else parts[0] * 3600 + parts[1] * 60 + parts[2]
    item["thumbnail"] = _thumbnail(renderer)
    if item["video_id"] and not item["thumbnail"]:
        item["thumbnail"] = f"https://i.ytimg.com/vi/{item['video_id']}/hqdefault.jpg"
    return item if item["title"] else None


def _parse_shelves(data):
    shelves = []
    for shelf in _walk(data, "musicCarouselShelfRenderer"):
        header = shelf.get("header", {}).get("musicCarouselShelfBasicHeaderRenderer", {})
        title = _runs_text(header.get("title", {}).get("runs", []))
        items = [i for i in (_parse_item(c) for c in shelf.get("contents", [])) if i]
        if items:
            shelves.append({"title": title or "More", "items": items, "has_songs": any(i["video_id"] for i in items)})
    for shelf in _walk(data, "musicShelfRenderer"):
        title = _runs_text(shelf.get("title", {}).get("runs", []))
        items = [i for i in (_parse_item(c) for c in shelf.get("contents", [])) if i]
        if items:
            shelves.append({"title": title or "More", "items": items, "has_songs": any(i["video_id"] for i in items)})
    return shelves


def _parse_header(data):
    for key in ("musicImmersiveHeaderRenderer", "musicDetailHeaderRenderer", "musicResponsiveHeaderRenderer"):
        for header in _walk(data, key):
            title = _runs_text(header.get("title", {}).get("runs", []))
            if not title:
                continue
            subtitle = _runs_text(header.get("subtitle", {}).get("runs", []))
            description = _runs_text(header.get("description", {}).get("runs", []))
            return {
                "title": title,
                "subtitle": subtitle,
                "description": description,
                "thumbnail": _thumbnail(header),
            }
    return {"title": "", "subtitle": "", "description": "", "thumbnail": ""}


def _parse_tracks(data):
    tracks = []
    for shelf in _walk(data, "musicPlaylistShelfRenderer"):
        for content in shelf.get("contents", []):
            item = _parse_item(content)
            if item and item["video_id"]:
                tracks.append(item)
    if not tracks:
        for shelf in _walk(data, "musicShelfRenderer"):
            for content in shelf.get("contents", []):
                item = _parse_item(content)
                if item and item["video_id"]:
                    tracks.append(item)
    return tracks


# ---------- client operations ----------

def home():
    data = _post("browse", {"browseId": "FEmusic_home"}, "yt:home", 600)
    shelves = _parse_shelves(data)
    # The anonymous home feed is mostly playlist cards; charts add playable songs.
    try:
        charts = _post("browse", {"browseId": "FEmusic_charts"}, "yt:charts", 600)
        seen = {s["title"] for s in shelves}
        chart_shelves = _parse_shelves(charts)
        # Open the first charts playlist so Home has press-play songs, not only cards.
        first_playlist = next(
            (i for s in chart_shelves for i in s["items"] if i["kind"] == "playlist" and i["browse_id"]),
            None,
        )
        if first_playlist:
            top = browse(first_playlist["browse_id"], first_playlist.get("params", ""))
            if top["tracks"]:
                shelves.append({"title": "Top songs today", "items": top["tracks"][:10], "has_songs": True})
        for shelf in chart_shelves:
            if shelf["title"] not in seen:
                shelves.append(shelf)
    except InnerTubeError:
        pass
    return shelves


def explore():
    moods_data = _post("browse", {"browseId": "FEmusic_moods_and_genres"}, "yt:moods", 3600)
    moods = []
    for btn in _walk(moods_data, "musicNavigationButtonRenderer"):
        text = _runs_text(btn.get("buttonText", {}).get("runs", []))
        browse = btn.get("clickCommand", {}).get("browseEndpoint", {})
        if text and browse.get("browseId"):
            moods.append({"title": text, "browse_id": browse["browseId"], "params": browse.get("params", "")})
    charts_data = _post("browse", {"browseId": "FEmusic_charts"}, "yt:charts", 600)
    return {"moods": moods, "shelves": _parse_shelves(charts_data)}


def browse(browse_id, params=""):
    body = {"browseId": browse_id}
    if params:
        body["params"] = params
    data = _post("browse", body, f"yt:browse:{browse_id}:{params}", 600)
    return {
        "header": _parse_header(data),
        "tracks": _parse_tracks(data),
        "shelves": _parse_shelves(data),
    }


SEARCH_FILTERS = [
    ("Songs", "EgWKAQIIAWoKEAoQAxAEEAkQBQ=="),
    ("Videos", "EgWKAQIQAWoKEAoQAxAEEAkQBQ=="),
    ("Albums", "EgWKAQIYAWoKEAoQAxAEEAkQBQ=="),
    ("Playlists", "EgWKAQIoAWoKEAoQAxAEEAkQBQ=="),
    ("Artists", "EgWKAQIgAWoKEAoQAxAEEAkQBQ=="),
]


def _search_items(data, limit=12):
    items, seen = [], set()
    for renderer in _walk(data, "musicResponsiveListItemRenderer"):
        item = _parse_item({"musicResponsiveListItemRenderer": renderer})
        if not item:
            continue
        marker = item["video_id"] or item["browse_id"]
        if marker and marker not in seen:
            seen.add(marker)
            items.append(item)
            if len(items) >= limit:
                break
    return items


def search(query):
    import hashlib
    digest = hashlib.md5(query.lower().encode()).hexdigest()
    groups = []
    for title, params in SEARCH_FILTERS:
        try:
            data = _post("search", {"query": query, "params": params},
                         f"yt:search:{digest}:{title}", 300)
        except InnerTubeError:
            continue
        items = _search_items(data)
        if items:
            groups.append({"title": title, "items": items,
                           "has_songs": any(i["video_id"] for i in items)})
    if not groups:  # fall back to one unfiltered search
        data = _post("search", {"query": query}, f"yt:search:{digest}:all", 300)
        items = _search_items(data, limit=20)
        if items:
            groups.append({"title": "Results", "items": items,
                           "has_songs": any(i["video_id"] for i in items)})
    return groups


def radio(video_id, limit=25):
    data = _post(
        "next",
        {"videoId": video_id, "playlistId": f"RDAMVM{video_id}", "isAudioOnly": True},
        f"yt:radio:{video_id}",
        300,
    )
    tracks = []
    for panel in _walk(data, "playlistPanelVideoRenderer"):
        vid = panel.get("videoId", "")
        if not vid:
            continue
        artists, artist_id, _, _ = _parse_subtitle_runs(panel.get("longBylineText", {}).get("runs", []))
        tracks.append({
            "video_id": vid,
            "title": _runs_text(panel.get("title", {}).get("runs", [])),
            "artist": ", ".join(artists),
            "artist_id": artist_id,
            "duration_text": _runs_text(panel.get("lengthText", {}).get("runs", [])),
            "duration_seconds": 210,
            "thumbnail": _thumbnail(panel) or f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
            "kind": "song",
        })
        if len(tracks) >= limit:
            break
    return tracks


# ---------- stream resolution (yt-dlp) ----------

def warm_async(video_ids):
    """Resolve stream URLs in the background so first plays start fast."""
    import threading

    def _warm():
        for vid in video_ids:
            try:
                stream_url(vid)
            except Exception:
                pass

    ids = [v for v in video_ids if v][:3]
    if ids:
        threading.Thread(target=_warm, daemon=True).start()


def stream_url(video_id):
    """Resolve a direct audio stream URL, cached until shortly before expiry."""
    key = f"yt:stream:{video_id}"
    hit = cache.get(key)
    if hit:
        return hit
    import yt_dlp

    opts = {
        "quiet": True,
        "no_warnings": True,
        "format": "bestaudio[ext=m4a]/bestaudio/best",
        "nocheckcertificate": os.environ.get("WAVE_STREAM_NOCHECK_CERT") == "1",
        "socket_timeout": 20,
        "extractor_args": {"youtube": {"player_client": ["visionos", "ios", "android_vr", "web"]}},
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(f"https://www.youtube.com/watch?v={video_id}", download=False)
    url = info.get("url", "")
    if not url:
        raise InnerTubeError("No audio stream available for this track.")
    result = {
        "url": url,
        "mime": "audio/mp4" if info.get("ext") == "m4a" else "audio/webm",
        "ext": info.get("ext") or "m4a",
        "duration": info.get("duration") or 0,
        "title": info.get("title", ""),
    }
    cache.set(key, result, 1500)
    return result

# ---------- Lyrics (Metrolist-style: synced first, plain fallback) ----------

_LRC_RE = re.compile(r"\[(\d{1,2}):(\d{2})(?:\.(\d{1,3}))?\]\s*(.*)")
_LRCLIB_HEADERS = {"User-Agent": "Wave/1.0 (personal YouTube Music client)"}


def _clean_track_title(title):
    t = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", title or "")
    t = re.sub(r"\s+", " ", t).strip(" -")
    return t or (title or "")


def _parse_lrc(text):
    lines = []
    for raw in (text or "").splitlines():
        m = _LRC_RE.match(raw.strip())
        if not m:
            continue
        t = int(m.group(1)) * 60 + int(m.group(2)) + (int((m.group(3) or "0").ljust(3, "0")) / 1000)
        lines.append({"t": round(t, 2), "text": m.group(4).strip()})
    lines.sort(key=lambda x: x["t"])
    return lines


def _lrclib_get(artist, title, duration):
    params = {"artist_name": artist, "track_name": title}
    if duration:
        params["duration"] = int(duration)
    try:
        r = requests.get("https://lrclib.net/api/get", params=params, headers=_LRCLIB_HEADERS, timeout=10)
        if r.status_code == 200:
            return r.json()
    except requests.RequestException:
        pass
    return None


def _lrclib_search(artist, title, duration):
    try:
        r = requests.get(
            "https://lrclib.net/api/search",
            params={"q": f"{artist} {title}".strip()},
            headers=_LRCLIB_HEADERS,
            timeout=10,
        )
        if r.status_code != 200:
            return None
        results = r.json()
    except (requests.RequestException, ValueError):
        return None
    if not results:
        return None
    if duration:
        close = [x for x in results if abs((x.get("duration") or 0) - duration) <= 5]
        if close:
            results = close
    synced = [x for x in results if x.get("syncedLyrics")]
    return (synced or results)[0]


def _ytm_lyrics(video_id):
    """Plain lyrics from YouTube Music's own lyrics tab, if present."""
    try:
        data = _post("next", {"videoId": video_id}, cache_key=f"yt:next:{video_id}", cache_ttl=3600)
    except InnerTubeError:
        return ""
    browse_id = ""
    for tab in _walk(data, "tabRenderer"):
        title = tab.get("title")
        if isinstance(title, dict):
            title = _runs_text(title.get("runs"))
        if (title or "").strip().lower() == "lyrics":
            browse_id, _ = _endpoint_info(tab.get("endpoint") or {})
            break
    if not browse_id:
        return ""
    try:
        page = _post("browse", {"browseId": browse_id}, cache_key=f"yt:lyrics:{video_id}", cache_ttl=3600)
    except InnerTubeError:
        return ""
    for shelf in _walk(page, "musicDescriptionShelfRenderer"):
        text = _runs_text((shelf.get("description") or {}).get("runs"))
        if text.strip():
            return text.strip()
    return ""


def lyrics(video_id, title="", artist="", duration=0):
    """Return {synced: [{t, text}], plain: str, source: str} for a track."""
    cache_key = f"yt:lyrics2:{video_id}"
    hit = cache.get(cache_key)
    if hit is not None:
        return hit
    clean = _clean_track_title(title)
    result = {"synced": [], "plain": "", "source": ""}
    entry = None
    if artist or clean:
        entry = _lrclib_get(artist, clean, duration) or _lrclib_search(artist, clean, duration)
    if entry:
        result["synced"] = _parse_lrc(entry.get("syncedLyrics"))
        result["plain"] = (entry.get("plainLyrics") or "").strip()
        if result["synced"] or result["plain"]:
            result["source"] = "LRCLIB"
    if not result["plain"] and not result["synced"] and video_id and video_id != "local":
        plain = _ytm_lyrics(video_id)
        if plain:
            result = {"synced": [], "plain": plain, "source": "YouTube Music"}
    if result["synced"] and not result["plain"]:
        result["plain"] = "\n".join(line["text"] for line in result["synced"] if line["text"])
    cache.set(cache_key, result, 3600)
    return result
