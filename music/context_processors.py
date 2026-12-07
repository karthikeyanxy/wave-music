from .models import Like, Playlist


def user_library(request):
    if not request.user.is_authenticated:
        return {"liked_ids": set(), "liked_video_ids": set(), "user_playlists": [], "ytm_connection": None, "ytm_playlists": []}
    likes = Like.objects.filter(user=request.user).select_related("song")
    from . import ytm as ytm_mod
    from django.core.cache import cache

    connection = ytm_mod.connection_for(request.user)
    ytm_playlists = []
    if connection:
        ytm_playlists = cache.get(f"ytm:playlists:{request.user.id}")
        if ytm_playlists is None:
            try:
                ytm_playlists = ytm_mod.account_playlists(ytm_mod.client_for(connection))
            except Exception:
                ytm_playlists = []
            cache.set(f"ytm:playlists:{request.user.id}", ytm_playlists, 600)
    return {
        "liked_ids": {like.song_id for like in likes},
        "liked_video_ids": {like.song.youtube_id for like in likes if like.song.youtube_id},
        "user_playlists": request.user.playlists.all(),
        "ytm_connection": connection,
        "ytm_playlists": ytm_playlists,
    }


def sidebar_data(request):
    playlists = Playlist.objects.filter(owner__isnull=True)
    if request.user.is_authenticated:
        playlists = playlists | request.user.playlists.all()
    return {"sidebar_playlists": playlists.distinct()[:10]}
