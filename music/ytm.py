"""YouTube Music account connection + sync via Google OAuth (device flow).

This is the same sign-in model Metrolist uses, minus cookies: the user
approves Wave on Google's own device page, Google issues an OAuth token,
and Wave talks to YouTube Music with that token through ytmusicapi.
Tokens are stored only in a private local file (media/private/), never
in the repository or the distributed zip.
"""
import json
import time
from pathlib import Path

from django.conf import settings
from django.core.cache import cache

from .models import Like, Playlist, PlaylistSong, YTMConnection


class YTMError(RuntimeError):
    pass


def friendly_error(exc):
    """Translate a raw Google/ytmusicapi failure into a plain next step."""
    text = str(exc)
    low = text.lower()
    # ytmusicapi surfaces an expired refresh token as KeyError('expires_in')
    # (Google returns invalid_grant JSON, which has no expires_in field).
    expired = (
        (isinstance(exc, KeyError) and "expires_in" in low)
        or "invalid_grant" in low
        or "expired" in low
        or "401" in low
        or "unauthorized" in low
        or "token refresh error" in low
        or "client/token mismatch" in low
    )
    if expired:
        return (
            "Your Google sign-in has expired (Google expires Testing-mode "
            "tokens after 7 days). Reconnect with Continue with Google to "
            "sync again — your synced Wave library below still works."
        )
    if "quota" in low or "rate" in low or "429" in low:
        return "Google is rate-limiting requests right now. Wait a few minutes and press Sync now."
    if "403" in low or "access_denied" in low or "blocked" in low:
        return (
            "Google blocked the request. Check that your account is a test "
            "user on the OAuth consent screen and that YouTube Data API v3 "
            "is enabled, then reconnect."
        )
    return text


def _credentials(client_id, client_secret):
    from ytmusicapi.auth.oauth import OAuthCredentials

    return OAuthCredentials(client_id, client_secret)


def start_flow(client_id, client_secret):
    """Begin the Google device flow; returns the code dict to show the user."""
    try:
        code = _credentials(client_id, client_secret).get_code()
    except Exception as exc:
        raise YTMError(f"Google rejected the OAuth client: {exc}")
    if not code.get("device_code"):
        raise YTMError(f"Google did not return a device code: {code}")
    return code


def poll_flow(client_id, client_secret, device_code):
    """Return a token dict when the user has approved, else None (pending)."""
    token = _credentials(client_id, client_secret).token_from_code(device_code)
    if token.get("error"):
        if token["error"] in ("authorization_pending", "slow_down"):
            return None
        raise YTMError(f"Google sign-in failed: {token.get('error_description') or token['error']}")
    token["expires_at"] = int(time.time()) + int(token.get("expires_in") or 3600)
    return token


def token_path_for(user_id):
    private = Path(settings.MEDIA_ROOT) / "private"
    private.mkdir(parents=True, exist_ok=True)
    return private / f"ytm-{user_id}.json"


def save_token(user_id, token):
    path = token_path_for(user_id)
    path.write_text(json.dumps(token), encoding="utf-8")
    try:
        path.chmod(0o600)
    except OSError:
        pass
    return str(path)


def client_for(connection):
    from ytmusicapi import YTMusic

    creds = _credentials(connection.client_id, connection.client_secret)
    return YTMusic(auth=connection.token_file, oauth_credentials=creds)


def client_from_token(token_file, client_id, client_secret):
    from ytmusicapi import YTMusic

    return YTMusic(auth=token_file, oauth_credentials=_credentials(client_id, client_secret))


def connection_for(user):
    if not user or not user.is_authenticated:
        return None
    return YTMConnection.objects.filter(user=user).first()


def _track_item(track):
    artists = track.get("artists") or []
    thumbs = track.get("thumbnails") or []
    duration = track.get("duration_seconds") or 0
    m, s = divmod(int(duration), 60)
    return {
        "video_id": track.get("videoId") or "",
        "title": track.get("title") or "",
        "artist": ", ".join(a.get("name", "") for a in artists if a.get("name")),
        "artist_id": (artists[0].get("id") if artists else "") or "",
        "duration_seconds": int(duration),
        "duration_text": track.get("duration") or f"{m}:{s:02d}",
        "thumbnail": thumbs[-1].get("url", "") if thumbs else "",
    }


def liked_tracks(client, limit=100):
    data = client.get_liked_songs(limit=limit)
    return [_track_item(t) for t in data.get("tracks", []) if t.get("videoId")]


def account_playlists(client):
    out = []
    for p in client.get_library_playlists(limit=50):
        pid = p.get("playlistId") or ""
        thumbs = p.get("thumbnails") or []
        out.append({
            "playlist_id": pid,
            "browse_id": "VL" + pid if pid and not pid.startswith("VL") else pid,
            "title": p.get("title") or "Playlist",
            "count": p.get("count"),
            "thumbnail": thumbs[-1].get("url", "") if thumbs else "",
        })
    return out


def library_albums(client):
    out = []
    for a in client.get_library_albums(limit=25):
        thumbs = a.get("thumbnails") or []
        artists = a.get("artists") or []
        out.append({
            "browse_id": a.get("browseId") or "",
            "title": a.get("title") or "",
            "artist": ", ".join(x.get("name", "") for x in artists if x.get("name")),
            "thumbnail": thumbs[-1].get("url", "") if thumbs else "",
        })
    return out


def library_artists(client):
    out = []
    for a in client.get_library_artists(limit=25):
        thumbs = a.get("thumbnails") or []
        out.append({
            "browse_id": a.get("browseId") or "",
            "title": a.get("artist") or "",
            "thumbnail": thumbs[-1].get("url", "") if thumbs else "",
        })
    return out


def quick_picks(client):
    """Personalized home shelf from the connected account, Wave shelf format."""
    home = client.get_home(limit=3)
    for shelf in home:
        items = []
        for c in shelf.get("contents", []):
            if c.get("videoId"):
                item = _track_item(c)
                item.update({"kind": "song", "id": item["video_id"], "subtitle": item["artist"]})
                items.append(item)
        if items:
            return {"title": shelf.get("title") or "Quick picks for you", "items": items[:12]}
    return None


def cached_library(user_id, connection):
    """Live library snapshot for the Library page, cached briefly."""
    key = f"ytm:library:{user_id}"
    hit = cache.get(key)
    if hit is not None:
        return hit
    client = client_for(connection)
    data = {
        "liked": liked_tracks(client, limit=50),
        "playlists": account_playlists(client),
        "albums": library_albums(client),
        "artists": library_artists(client),
    }
    cache.set(key, data, 300)
    return data


def sync_import(user, connection, ensure_song):
    """Import liked songs + account playlists into Wave's local library."""
    from django.utils import timezone

    client = client_for(connection)
    liked_count = 0
    for item in liked_tracks(client, limit=200):
        song = ensure_song(item)
        if song:
            _, created = Like.objects.get_or_create(user=user, song=song)
            liked_count += 1 if created else 0
    playlist_count = 0
    for p in account_playlists(client):
        if not p["playlist_id"] or p["playlist_id"] == "LM":
            continue
        playlist, _ = Playlist.objects.get_or_create(
            owner=user, ytm_id=p["playlist_id"],
            defaults={"title": p["title"][:200], "description": "Synced from YouTube Music", "cover_class": "c-violet"},
        )
        if playlist.title != p["title"][:200]:
            playlist.title = p["title"][:200]
            playlist.save(update_fields=["title"])
        try:
            full = client.get_playlist(p["playlist_id"], limit=200)
        except Exception:
            continue
        order = 0
        for t in full.get("tracks", []):
            if not t.get("videoId"):
                continue
            song = ensure_song(_track_item(t))
            if not song:
                continue
            order += 1
            PlaylistSong.objects.get_or_create(playlist=playlist, song=song, defaults={"order": order})
        playlist_count += 1
    connection.last_synced_at = timezone.now()
    connection.save(update_fields=["last_synced_at"])
    cache.delete(f"ytm:library:{user.id}")
    return {"liked_new": liked_count, "playlists": playlist_count}


def rate(connection, video_id, liked):
    from ytmusicapi import LikeStatus

    client_for(connection).rate_song(video_id, LikeStatus.LIKE if liked else LikeStatus.INDIFFERENT)


def add_to_account_playlist(connection, playlist_id, video_id):
    client_for(connection).add_playlist_items(playlist_id, [video_id])
