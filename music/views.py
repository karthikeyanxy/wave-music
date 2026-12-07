import json
import re
from pathlib import Path

import requests
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.models import User
from django.conf import settings as dj_settings
from django.contrib.auth.decorators import login_required
from django.db.models import Q, Count
from django.http import Http404, JsonResponse, StreamingHttpResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.views.decorators.http import require_POST
from .forms import RegisterForm, PlaylistForm
from .models import Song, Album, Playlist, PlaylistSong, Like, MOODS
from . import innertube
from . import ytm as ytm_mod
from .models import YTMConnection
from .models import Artist
from .youtube import search_ytmusic, search_data_api, import_songs, fetch_link_song

def _local_home(request):
    return render(request, "music/home_local.html", {
        "videos": Song.objects.filter(is_video=True).order_by("-views")[:8],
        "new_albums": Album.objects.filter(is_new=True).select_related("artist")[:8],
        "trending": Song.objects.filter(is_trending=True).order_by("trending_rank")[:8],
        "playlists": Playlist.objects.filter(owner__isnull=True)[:6],
        "hitlist": Playlist.objects.filter(slug="the-hit-list").first(),
    })

def home(request):
    if innertube.enabled():
        try:
            sections = innertube.home()
            if sections:
                connection = ytm_mod.connection_for(request.user)
                if connection:
                    try:
                        picks = ytm_mod.quick_picks(ytm_mod.client_for(connection))
                        if picks:
                            sections = [picks] + sections
                    except Exception:
                        pass
                innertube.warm_async([i["video_id"] for s in sections for i in s["items"] if i["video_id"]])
                return render(request, "music/home.html", {
                    "sections": sections,
                    "hitlist": Playlist.objects.filter(slug="the-hit-list").first(),
                })
        except Exception:
            pass
    return _local_home(request)

def home_local(request):
    return _local_home(request)

def playlist_detail(request, slug):
    playlist = get_object_or_404(Playlist, slug=slug)
    if playlist.owner_id and playlist.owner_id != request.user.id:
        return redirect("explore")
    return render(request, "music/playlist_detail.html", {"playlist": playlist, "songs": playlist.ordered_songs})

def album_detail(request, slug):
    album = get_object_or_404(Album.objects.select_related("artist"), slug=slug)
    return render(request, "music/album_detail.html", {"album": album, "songs": album.songs.select_related("artist").all()})

def explore(request):
    if innertube.enabled():
        try:
            data = innertube.explore()
            if data["moods"] or data["shelves"]:
                return render(request, "music/explore.html", {"live": True, **data})
        except Exception:
            pass
    counts = dict(Song.objects.values_list("mood").annotate(n=Count("id")))
    moods = [{"slug": s, "label": l, "css": c, "sub": sub, "count": counts.get(s, 0)} for s, l, c, sub in MOODS]
    return render(request, "music/explore.html", {"live": False, "moods": moods, "playlists": Playlist.objects.filter(owner__isnull=True)})

def browse_page(request, browse_id):
    """Generic live page: mood/genre lists, playlists, albums, artists."""
    if not innertube.enabled():
        raise Http404("Live YouTube client is disabled.")
    try:
        data = innertube.browse(browse_id, request.GET.get("params", ""))
    except Exception as exc:
        messages.error(request, f"Could not load this from YouTube Music: {exc}")
        return redirect("explore")
    title = request.GET.get("title", "").strip()
    if title and data["header"]["title"] in ("", "YouTube Music"):
        data["header"]["title"] = title
    elif data["header"]["title"] in ("", "YouTube Music") and data["shelves"]:
        data["header"]["title"] = data["shelves"][0]["title"]
    innertube.warm_async([t["video_id"] for t in data["tracks"]])
    return render(request, "music/browse.html", {**data, "browse_id": browse_id})

def mood_detail(request, slug):
    mood = next((m for m in MOODS if m[0] == slug), None)
    if not mood:
        return redirect("explore")
    songs = Song.objects.filter(mood=slug).select_related("artist", "album").order_by("-plays")
    return render(request, "music/mood_detail.html", {"mood": {"slug": mood[0], "label": mood[1], "css": mood[2], "sub": mood[3]}, "songs": songs})

def search(request):
    q = request.GET.get("q", "").strip()
    kind = request.GET.get("type", "all")
    if q and innertube.enabled():
        try:
            groups = innertube.search(q)
            if groups:
                innertube.warm_async([i["video_id"] for g in groups for i in g["items"] if i["video_id"]])
                return render(request, "music/search.html", {"q": q, "kind": kind, "live": True, "groups": groups})
        except Exception:
            pass
    songs = albums = playlists = []
    if q:
        if kind in ("all", "songs"):
            songs = Song.objects.filter(Q(title__icontains=q) | Q(artist__name__icontains=q) | Q(album__title__icontains=q) | Q(mood__icontains=q)).select_related("artist", "album").distinct()
        if kind in ("all", "albums"):
            albums = Album.objects.filter(Q(title__icontains=q) | Q(artist__name__icontains=q)).select_related("artist")
        if kind in ("all", "playlists"):
            playlists = Playlist.objects.filter(owner__isnull=True).filter(Q(title__icontains=q) | Q(description__icontains=q))
    return render(request, "music/search.html", {"q": q, "kind": kind, "live": False, "songs": songs, "albums": albums, "playlists": playlists})

@login_required
def library(request):
    if request.method == "POST":
        form = PlaylistForm(request.POST)
        if form.is_valid():
            Playlist.objects.create(title=form.cleaned_data["title"], owner=request.user, cover_class="c-violet", description="Your playlist")
            messages.success(request, "Playlist created.")
            return redirect("library")
    liked = Song.objects.filter(likes__user=request.user).select_related("artist", "album")
    uploads = Song.objects.filter(audio_file__gt="").select_related("artist", "album")
    connection = ytm_mod.connection_for(request.user)
    ytm_data, ytm_error = None, ""
    if connection:
        try:
            ytm_data = ytm_mod.cached_library(request.user.id, connection)
        except Exception as exc:
            ytm_error = ytm_mod.friendly_error(exc)
    return render(request, "music/library.html", {"liked": liked, "my_playlists": request.user.playlists.all(), "form": PlaylistForm(), "uploads": uploads, "ytm_connection": connection, "ytm_data": ytm_data, "ytm_error": ytm_error})

@login_required
@require_POST
def toggle_like(request, song_id):
    song = get_object_or_404(Song, id=song_id)
    like, created = Like.objects.get_or_create(user=request.user, song=song)
    if not created:
        like.delete()
    return JsonResponse({"liked": created, "song_id": song.id})

@login_required
@require_POST
def add_to_playlist(request):
    playlist = get_object_or_404(Playlist, id=request.POST.get("playlist_id"), owner=request.user)
    song = get_object_or_404(Song, id=request.POST.get("song_id"))
    order = playlist.playlistsong_set.count() + 1
    PlaylistSong.objects.get_or_create(playlist=playlist, song=song, defaults={"order": order})
    messages.success(request, f"Added to {playlist.title}.")
    return redirect(request.POST.get("next") or "library")

def register(request):
    if request.method == "POST":
        form = RegisterForm(request.POST)
        if form.is_valid():
            user = form.save(); login(request, user)
            return redirect("library")
    else:
        form = RegisterForm()
    return render(request, "music/register.html", {"form": form})

@login_required
def import_youtube_page(request):
    results, imported = [], None
    if request.method == "POST":
        query = request.POST.get("query", "").strip()
        mood = request.POST.get("mood", "chill")
        source = request.POST.get("source", "ytmusic")
        try:
            limit = max(1, min(25, int(request.POST.get("limit") or 10)))
        except ValueError:
            limit = 10
        try:
            if source == "link":
                results = [fetch_link_song(query)]
            elif source == "ytmusic":
                results = search_ytmusic(query, limit)
            else:
                results = search_data_api(query, limit)
            imported = import_songs(results, mood=mood)
            messages.success(request, f"Imported {imported[0]} new and updated {imported[1]} songs from YouTube.")
        except Exception as exc:
            messages.error(request, f"YouTube import failed: {exc}")
    return render(request, "music/import_youtube.html", {
        "moods": MOODS, "results": results,
        "api_key_configured": bool(getattr(settings, "YOUTUBE_API_KEY", "")),
    })


def _ensure_yt_song(data):
    """Create (once) a local Song row for a live YouTube track being saved."""
    from django.utils.text import slugify
    video_id = (data.get("video_id") or "").strip()
    if not video_id:
        return None
    song = Song.objects.filter(youtube_id=video_id).first()
    if song:
        return song
    artist_name = (data.get("artist") or "YouTube")[:160]
    artist = Artist.objects.filter(name=artist_name).first()
    if artist is None:
        base = slugify(artist_name)[:40] or "youtube"
        slug, n = base, 2
        while Artist.objects.filter(slug=slug).exists():
            slug = f"{base}-{n}"; n += 1
        artist = Artist.objects.create(name=artist_name, slug=slug)
    title = (data.get("title") or f"YouTube track {video_id}")[:200]
    base = f"{slugify(title)[:36]}-{video_id[:8].lower()}" or video_id.lower()
    slug, n = base, 2
    while Song.objects.filter(slug=slug).exists():
        slug = f"{base}-{n}"; n += 1
    return Song.objects.create(
        title=title, slug=slug, artist=artist,
        duration_seconds=_parse_clock(data.get("duration_text") or "") or 210,
        mood="chill", youtube_id=video_id,
        thumbnail_url=data.get("thumbnail") or f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg",
    )


@login_required
@require_POST
def like_yt(request):
    try:
        data = json.loads(request.body or "{}")
    except json.JSONDecodeError:
        data = request.POST
    song = _ensure_yt_song(data)
    if song is None:
        return JsonResponse({"error": "Missing video_id"}, status=400)
    like, created = Like.objects.get_or_create(user=request.user, song=song)
    if not created:
        like.delete()
    connection = ytm_mod.connection_for(request.user)
    if connection and song.youtube_id:
        try:
            ytm_mod.rate(connection, song.youtube_id, created)
        except Exception:
            pass
    return JsonResponse({"liked": created, "song_id": song.id, "video_id": song.youtube_id})


@login_required
@require_POST
def add_to_playlist_yt(request):
    song = _ensure_yt_song(request.POST)
    if song is None:
        messages.error(request, "Could not add that song.")
        return redirect(request.POST.get("next") or "library")
    playlist = get_object_or_404(Playlist, id=request.POST.get("playlist_id"), owner=request.user)
    order = playlist.playlistsong_set.count() + 1
    PlaylistSong.objects.get_or_create(playlist=playlist, song=song, defaults={"order": order})
    messages.success(request, f"Added to {playlist.title}.")
    return redirect(request.POST.get("next") or "library")


def stream_proxy(request, video_id):
    """Resolve and proxy the audio stream so the browser can play and seek."""
    try:
        info = innertube.stream_url(video_id)
    except Exception as exc:
        return JsonResponse({"error": f"Stream unavailable: {exc}"}, status=502)
    if request.GET.get("warm"):
        return JsonResponse({"ready": True})
    headers = {}
    if request.headers.get("Range"):
        headers["Range"] = request.headers["Range"]
    upstream = requests.get(
        info["url"], headers=headers, stream=True, timeout=30,
        verify=not settings.WAVE_STREAM_NOCHECK_CERT,
    )
    if upstream.status_code not in (200, 206):
        return JsonResponse({"error": "Stream source refused the request."}, status=502)
    response = StreamingHttpResponse(
        upstream.iter_content(chunk_size=64 * 1024),
        status=upstream.status_code,
        content_type=upstream.headers.get("Content-Type", info["mime"]),
    )
    for header in ("Content-Length", "Content-Range"):
        if upstream.headers.get(header):
            response[header] = upstream.headers[header]
    response["Accept-Ranges"] = "bytes"
    return response


def lyrics_api(request, video_id):
    try:
        duration = int(float(request.GET.get("duration") or 0))
    except ValueError:
        duration = 0
    data = innertube.lyrics(
        video_id,
        title=request.GET.get("title", ""),
        artist=request.GET.get("artist", ""),
        duration=duration,
    )
    return JsonResponse(data)


def download_track(request, video_id):
    """Download a track's audio file (Metrolist-style offline save)."""
    try:
        info = innertube.stream_url(video_id)
    except Exception as exc:
        return JsonResponse({"error": f"Download unavailable: {exc}"}, status=502)
    try:
        upstream = requests.get(info["url"], stream=True, timeout=30, headers=info.get("headers") or {})
    except requests.RequestException as exc:
        return JsonResponse({"error": f"Download unavailable: {exc}"}, status=502)
    if upstream.status_code not in (200, 206):
        return JsonResponse({"error": f"Upstream returned {upstream.status_code}"}, status=502)
    title = re.sub(r"[^A-Za-z0-9 _.-]+", "", request.GET.get("title", "wave-track")).strip() or "wave-track"
    ext = info.get("ext") or "m4a"
    resp = StreamingHttpResponse(upstream.iter_content(chunk_size=65536), content_type=info.get("mime") or "audio/mp4")
    resp["Content-Disposition"] = f'attachment; filename="{title}.{ext}"'
    if upstream.headers.get("Content-Length"):
        resp["Content-Length"] = upstream.headers["Content-Length"]
    return resp


def google_connect(request):
    """Sign in with Google (device flow) and/or connect YouTube Music."""
    connection = ytm_mod.connection_for(request.user)
    if request.method == "POST":
        client_id = (request.POST.get("client_id") or dj_settings.GOOGLE_OAUTH_CLIENT_ID).strip()
        client_secret = (request.POST.get("client_secret") or dj_settings.GOOGLE_OAUTH_CLIENT_SECRET).strip()
        if not client_id or not client_secret:
            return JsonResponse({"error": "Enter your Google OAuth client ID and secret first (steps are on this page)."}, status=400)
        try:
            code = ytm_mod.start_flow(client_id, client_secret)
        except ytm_mod.YTMError as exc:
            return JsonResponse({"error": str(exc)}, status=502)
        request.session["ytm_flow"] = {"client_id": client_id, "client_secret": client_secret, "device_code": code["device_code"]}
        return JsonResponse({
            "user_code": code.get("user_code"),
            "verification_url": code.get("verification_url") or "https://www.google.com/device",
            "interval": code.get("interval") or 5,
        })
    return render(request, "music/google_connect.html", {
        "connection": connection,
        "env_client_id": dj_settings.GOOGLE_OAUTH_CLIENT_ID,
        "has_env_client": bool(dj_settings.GOOGLE_OAUTH_CLIENT_ID and dj_settings.GOOGLE_OAUTH_CLIENT_SECRET),
    })


@require_POST
def google_poll(request):
    flow = request.session.get("ytm_flow")
    if not flow:
        return JsonResponse({"error": "No sign-in in progress. Start again."}, status=400)
    try:
        token = ytm_mod.poll_flow(flow["client_id"], flow["client_secret"], flow["device_code"])
    except ytm_mod.YTMError as exc:
        return JsonResponse({"error": str(exc)}, status=502)
    if token is None:
        return JsonResponse({"status": "pending"})
    user = request.user if request.user.is_authenticated else None
    tmp_user_id = user.id if user else 0
    token_file = ytm_mod.save_token(tmp_user_id or "pending", token)
    try:
        client = ytm_mod.client_from_token(token_file, flow["client_id"], flow["client_secret"])
        info = client.get_account_info()
    except Exception as exc:
        return JsonResponse({"error": f"Signed in, but YouTube Music account lookup failed: {exc}"}, status=502)
    account_name = info.get("accountName") or "YouTube Music user"
    handle = (info.get("channelHandle") or "").lstrip("@")
    if user is None:
        base = re.sub(r"[^A-Za-z0-9_.-]+", "", handle) or "ytm-user"
        username, n = base[:140], 2
        while User.objects.filter(username=username).exists():
            username = f"{base[:130]}-{n}"; n += 1
        user = User.objects.create_user(username=username)
        user.set_unusable_password()
        user.save()
        login(request, user)
        token_file = ytm_mod.save_token(user.id, token)
    connection, _ = YTMConnection.objects.update_or_create(
        user=user,
        defaults={
            "client_id": flow["client_id"], "client_secret": flow["client_secret"],
            "token_file": token_file, "account_name": account_name,
            "channel_handle": handle, "photo_url": info.get("accountPhotoUrl") or "",
        },
    )
    request.session.pop("ytm_flow", None)
    synced = {}
    try:
        synced = ytm_mod.sync_import(user, connection, _ensure_yt_song)
    except Exception:
        synced = {}
    messages.success(request, f"Connected to YouTube Music as {account_name}. Library synced.")
    return JsonResponse({"status": "ok", "redirect": "/library/", "synced": synced})


@login_required
@require_POST
def ytm_sync_now(request):
    connection = ytm_mod.connection_for(request.user)
    if not connection:
        messages.error(request, "Connect YouTube Music first.")
        return redirect("google_connect")
    try:
        result = ytm_mod.sync_import(request.user, connection, _ensure_yt_song)
        messages.success(request, f"Synced: {result['liked_new']} new liked songs, {result['playlists']} playlists.")
    except Exception as exc:
        messages.error(request, f"Sync failed: {ytm_mod.friendly_error(exc)}")
    return redirect("library")


@login_required
@require_POST
def ytm_disconnect(request):
    connection = ytm_mod.connection_for(request.user)
    if connection:
        try:
            Path(connection.token_file).unlink(missing_ok=True)
        except OSError:
            pass
        connection.delete()
        messages.success(request, "YouTube Music disconnected. Your Wave library stays as it is.")
    return redirect("library")


@login_required
@require_POST
def add_to_ytm_playlist(request):
    connection = ytm_mod.connection_for(request.user)
    video_id = request.POST.get("video_id", "")
    playlist_id = request.POST.get("ytm_playlist_id", "")
    if connection and video_id and playlist_id:
        try:
            ytm_mod.add_to_account_playlist(connection, playlist_id, video_id)
            messages.success(request, "Added to your YouTube Music playlist.")
        except Exception as exc:
            messages.error(request, f"Could not add on YouTube Music: {exc}")
    return redirect(request.POST.get("next") or "library")


def radio_api(request, video_id):
    try:
        tracks = innertube.radio(video_id)
    except Exception as exc:
        return JsonResponse({"error": str(exc), "tracks": []}, status=502)
    return JsonResponse({"tracks": tracks})


def _parse_clock(text):
    parts = [p for p in str(text).strip().split(":") if p.isdigit()]
    if len(parts) == 2:
        return int(parts[0]) * 60 + int(parts[1])
    if len(parts) == 3:
        return int(parts[0]) * 3600 + int(parts[1]) * 60 + int(parts[2])
    return 0
