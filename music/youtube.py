"""YouTube / YouTube Music client helpers for Wave.

Playback always uses the official YouTube embed player in the browser.
This module only fetches catalogue metadata (titles, durations, thumbnails)
so Wave can act as a client UI over YouTube content:

- search_ytmusic(): YouTube Music search via the unofficial ytmusicapi
  library (no API key needed for public search; not endorsed by Google).
- search_data_api(): official YouTube Data API v3 search (needs a free
  API key in the YOUTUBE_API_KEY environment variable).
"""
import json
import re
import urllib.parse
import urllib.request

from django.conf import settings
from django.utils.text import slugify

from .models import Artist, Album, Song


def parse_iso8601_duration(value):
    m = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", value or "")
    if not m:
        return 210
    h, mi, s = (int(x) if x else 0 for x in m.groups())
    return h * 3600 + mi * 60 + s


def parse_clock_duration(value):
    parts = [int(p) for p in str(value or "0").split(":") if p.strip().isdigit()]
    if len(parts) == 3:
        return parts[0] * 3600 + parts[1] * 60 + parts[2]
    if len(parts) == 2:
        return parts[0] * 60 + parts[1]
    return 210


def thumbnail_for(video_id):
    return f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg" if video_id else ""


def search_ytmusic(query, limit=10):
    try:
        from ytmusicapi import YTMusic
    except ImportError as exc:
        raise RuntimeError("ytmusicapi is not installed. Run: pip install -r requirements.txt") from exc
    yt = YTMusic()
    results = yt.search(query, filter="songs", limit=limit)
    songs = []
    for r in results:
        vid = r.get("videoId")
        if not vid:
            continue
        artists = r.get("artists") or [{}]
        thumbs = r.get("thumbnails") or []
        songs.append({
            "youtube_id": vid,
            "title": r.get("title") or "Untitled",
            "artist": artists[0].get("name") or "Unknown artist",
            "album": (r.get("album") or {}).get("name") or "",
            "duration_seconds": r.get("duration_seconds") or parse_clock_duration(r.get("duration")),
            "thumbnail_url": thumbs[-1]["url"] if thumbs else thumbnail_for(vid),
            "views": 0,
        })
    return songs


def _get_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "WaveMusic/1.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def search_data_api(query, limit=10):
    key = getattr(settings, "YOUTUBE_API_KEY", "")
    if not key:
        raise RuntimeError(
            "No YouTube API key configured. Create one in Google Cloud Console "
            "(enable YouTube Data API v3), then set the YOUTUBE_API_KEY environment variable."
        )
    params = urllib.parse.urlencode({
        "part": "snippet", "q": query, "type": "video", "videoCategoryId": "10",
        "maxResults": limit, "key": key,
    })
    data = _get_json(f"https://www.googleapis.com/youtube/v3/search?{params}")
    ids = [item["id"]["videoId"] for item in data.get("items", []) if item.get("id", {}).get("videoId")]
    if not ids:
        return []
    params = urllib.parse.urlencode({
        "part": "snippet,contentDetails,statistics", "id": ",".join(ids), "key": key,
    })
    details = _get_json(f"https://www.googleapis.com/youtube/v3/videos?{params}")
    songs = []
    for item in details.get("items", []):
        snip = item.get("snippet", {})
        vid = item["id"]
        artist = (snip.get("channelTitle") or "Unknown artist").replace(" - Topic", "")
        songs.append({
            "youtube_id": vid,
            "title": snip.get("title") or "Untitled",
            "artist": artist,
            "album": "",
            "duration_seconds": parse_iso8601_duration(item.get("contentDetails", {}).get("duration")),
            "thumbnail_url": (snip.get("thumbnails", {}).get("high") or {}).get("url") or thumbnail_for(vid),
            "views": int(item.get("statistics", {}).get("viewCount") or 0),
        })
    return songs


def import_songs(results, mood="chill"):
    """Save search results as Wave songs. Returns (created, updated) counts."""
    created = updated = 0
    for r in results:
        artist, _ = Artist.objects.get_or_create(name=r["artist"][:160])
        album = None
        if r.get("album"):
            album, _ = Album.objects.get_or_create(title=r["album"][:200], artist=artist)
        defaults = {
            "artist": artist, "album": album, "mood": mood,
            "duration_seconds": r["duration_seconds"] or 210,
            "youtube_id": r["youtube_id"], "thumbnail_url": r["thumbnail_url"],
            "views": r.get("views") or 0, "plays": r.get("views") or 0,
        }
        song = Song.objects.filter(youtube_id=r["youtube_id"]).first() or             Song.objects.filter(title__iexact=r["title"], artist=artist).first()
        if song:
            for k, v in defaults.items():
                setattr(song, k, v)
            song.save()
            updated += 1
        else:
            slug = slugify(r["title"])[:42] or "song"
            base, n = slug, 2
            while Song.objects.filter(slug=slug).exists():
                slug = f"{base}-{n}"; n += 1
            Song.objects.create(title=r["title"][:200], slug=slug, **defaults)
            created += 1
    return created, updated


_VIDEO_ID_RE = re.compile(r"(?:v=|youtu\.be/|/embed/|/shorts/|/live/)([A-Za-z0-9_-]{11})")
_BARE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")


def parse_youtube_id(text):
    """Extract a YouTube video ID from a watch/music/short/embed link or a bare ID."""
    text = (text or "").strip()
    if _BARE_ID_RE.match(text):
        return text
    m = _VIDEO_ID_RE.search(text)
    return m.group(1) if m else ""


def fetch_link_song(link):
    """Build a song dict from a pasted YouTube link. Uses oEmbed for the real
    title/artist when reachable; falls back to a placeholder so pasting a
    link still works on networks where the metadata fetch is blocked."""
    vid = parse_youtube_id(link)
    if not vid:
        raise RuntimeError("That does not look like a YouTube link. Paste a youtube.com or music.youtube.com song link.")
    title, artist = f"YouTube track {vid}", "YouTube"
    try:
        url = "https://www.youtube.com/oembed?" + urllib.parse.urlencode(
            {"url": f"https://www.youtube.com/watch?v={vid}", "format": "json"})
        data = _get_json(url)
        title = data.get("title") or title
        artist = (data.get("author_name") or artist).replace(" - Topic", "")
    except Exception:
        pass  # offline fallback: playback still works through the embed player
    return {
        "youtube_id": vid, "title": title[:200], "artist": artist[:160], "album": "",
        "duration_seconds": 210, "thumbnail_url": thumbnail_for(vid), "views": 0,
    }
