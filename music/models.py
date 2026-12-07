from django.conf import settings
from django.db import models
from django.utils.text import slugify

MOODS = [
    ("chill", "Chill", "c-chill", "Coffee shop blend"),
    ("commute", "Commute", "c-commute", "Feel-good drive"),
    ("energize", "Energize", "c-energize", "Pump-up"),
    ("feel-good", "Feel good", "c-feelgood", "Sunshine indie"),
    ("focus", "Focus", "c-focus", "Lofi loft"),
    ("gaming", "Gaming", "c-gaming", "Boss-level beats"),
    ("hanukkah", "Hanukkah", "c-hanukkah", "Festival of lights"),
    ("party", "Party", "c-party", "Dance floor"),
    ("romance", "Romance", "c-romance", "Bollywood romance"),
    ("sad", "Sad", "c-sad", "Bollywood melancholy"),
]
MOOD_CHOICES = [(m[0], m[1]) for m in MOODS]

def fmt_count(n):
    if n >= 1_000_000:
        v = n / 1_000_000
        return (f"{v:.1f}".rstrip("0").rstrip(".")) + "M"
    if n >= 1_000:
        v = n / 1_000
        return (f"{v:.1f}".rstrip("0").rstrip(".")) + "K"
    return str(n)

class Artist(models.Model):
    name = models.CharField(max_length=160)
    slug = models.SlugField(unique=True, blank=True)
    def save(self, *a, **kw):
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*a, **kw)
    def __str__(self): return self.name

class Album(models.Model):
    title = models.CharField(max_length=200)
    artist = models.ForeignKey(Artist, on_delete=models.CASCADE, related_name="albums")
    slug = models.SlugField(unique=True, blank=True)
    cover_class = models.CharField(max_length=40, default="c-violet")
    cover_text = models.CharField(max_length=60, blank=True)
    year = models.PositiveIntegerField(default=2026)
    is_new = models.BooleanField(default=False)
    def save(self, *a, **kw):
        if not self.slug:
            self.slug = slugify(self.title)
        super().save(*a, **kw)
    def __str__(self): return self.title

class Song(models.Model):
    title = models.CharField(max_length=200)
    slug = models.SlugField(unique=True, blank=True)
    artist = models.ForeignKey(Artist, on_delete=models.CASCADE, related_name="songs")
    album = models.ForeignKey(Album, on_delete=models.SET_NULL, null=True, blank=True, related_name="songs")
    duration_seconds = models.PositiveIntegerField(default=210)
    mood = models.CharField(max_length=30, choices=MOOD_CHOICES, default="chill")
    plays = models.PositiveIntegerField(default=0)
    views = models.PositiveIntegerField(default=0)
    is_video = models.BooleanField(default=False)
    is_trending = models.BooleanField(default=False)
    trending_rank = models.PositiveIntegerField(default=99)
    cover_class = models.CharField(max_length=40, default="c-violet")
    bpm = models.PositiveIntegerField(default=100)
    root_note = models.PositiveIntegerField(default=57, help_text="MIDI root note for the built-in preview synth")
    scale_type = models.CharField(max_length=10, choices=[("major", "Major"), ("minor", "Minor")], default="major")
    audio_file = models.FileField(upload_to="songs/", blank=True, null=True, help_text="Optional real MP3. When empty, the built-in preview synth plays.")
    youtube_id = models.CharField(max_length=20, blank=True, db_index=True, help_text="YouTube video ID (the part after watch?v=). Plays through the official YouTube embed player.")
    thumbnail_url = models.URLField(blank=True, help_text="Cover image URL, e.g. a YouTube thumbnail.")
    def save(self, *a, **kw):
        if not self.slug:
            self.slug = slugify(self.title)
        super().save(*a, **kw)
    @property
    def duration_label(self):
        m, s = divmod(self.duration_seconds, 60)
        return f"{m}:{s:02d}"
    @property
    def plays_label(self): return fmt_count(self.plays)
    @property
    def views_label(self): return fmt_count(self.views)
    @property
    def cover_initials(self):
        words = [w for w in self.title.replace("|", " ").split() if w[0].isalnum()]
        return "".join(w[0].upper() for w in words[:2]) or "W"
    def __str__(self): return f"{self.title} - {self.artist.name}"

class Playlist(models.Model):
    title = models.CharField(max_length=200)
    slug = models.SlugField(unique=True, blank=True)
    description = models.CharField(max_length=300, blank=True)
    cover_class = models.CharField(max_length=40, default="c-hitlist")
    cover_text = models.CharField(max_length=60, blank=True)
    tag = models.CharField(max_length=40, blank=True)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True, related_name="playlists")
    ytm_id = models.CharField(max_length=80, blank=True, db_index=True, help_text="YouTube Music playlist ID when synced from a connected account.")
    songs = models.ManyToManyField(Song, through="PlaylistSong", related_name="playlists")
    def save(self, *a, **kw):
        if not self.slug:
            self.slug = slugify(self.title)
        super().save(*a, **kw)
    @property
    def ordered_songs(self):
        return Song.objects.filter(playlistsong__playlist=self).order_by("playlistsong__order")
    @property
    def total_label(self):
        total = sum(s.duration_seconds for s in self.ordered_songs)
        h, rem = divmod(total, 3600); m = rem // 60
        return f"{h}h {m}m" if h else f"{m} min"
    def __str__(self): return self.title

class PlaylistSong(models.Model):
    playlist = models.ForeignKey(Playlist, on_delete=models.CASCADE)
    song = models.ForeignKey(Song, on_delete=models.CASCADE)
    order = models.PositiveIntegerField(default=1)
    class Meta:
        ordering = ["order"]
        unique_together = ("playlist", "song")

class Like(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="likes")
    song = models.ForeignKey(Song, on_delete=models.CASCADE, related_name="likes")
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        unique_together = ("user", "song")

class YTMConnection(models.Model):
    """A user's connected YouTube Music account (Google OAuth device flow).

    The OAuth token itself lives in a private file under media/private/
    (never in the repo or zip); this row only points at it.
    """
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="ytm_connection")
    client_id = models.CharField(max_length=220)
    client_secret = models.CharField(max_length=220)
    token_file = models.CharField(max_length=300)
    account_name = models.CharField(max_length=160, blank=True)
    channel_handle = models.CharField(max_length=120, blank=True)
    photo_url = models.URLField(blank=True)
    connected_at = models.DateTimeField(auto_now_add=True)
    last_synced_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"YouTube Music: {self.account_name or self.user.username}"
