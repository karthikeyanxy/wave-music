from django.contrib import admin
from .models import Artist, Album, Song, Playlist, PlaylistSong, Like
class PlaylistSongInline(admin.TabularInline):
    model = PlaylistSong; extra = 1
@admin.register(Playlist)
class PlaylistAdmin(admin.ModelAdmin):
    list_display = ["title", "owner", "tag"]; inlines = [PlaylistSongInline]
@admin.register(Song)
class SongAdmin(admin.ModelAdmin):
    list_display = ["title", "artist", "album", "mood", "plays", "youtube_id", "is_trending"]
    list_filter = ["mood", "is_video", "is_trending"]; search_fields = ["title", "artist__name", "youtube_id"]
admin.site.register([Artist, Album, Like])
