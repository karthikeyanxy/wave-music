from django.core.management.base import BaseCommand
from music.models import Artist, Album, Song, Playlist, PlaylistSong

ARTISTS = ["Olivia Rodrigo","Bruno Mars","Olivia Dean","Ella Langley","Sabrina Carpenter","Billie Eilish","Shaboozey","Anirudh Ravichander","RERN","Zee Music Company","Shae Gill","Pawan Singh","Lofi Loft","Feel-Good Band","Pulse","Indie Waves","Pixel Hearts","Blue Note Ensemble","Party People","Romantic Strings","Sad Strings","Chillhop Collective","Bajao Bhakti"]
ALBUMS = [
    ("Jailer 2 (Original Motion Picture Soundtrack)","Anirudh Ravichander","c-red","JAILER 2",True),
    ("A Beautiful Journey","RERN","c-sunset","RERN",True),
    ("Tabassum - Batwara 1947","Zee Music Company","c-rose","TABASSUM",True),
    ("The Hit List Sessions","Olivia Rodrigo","c-hitlist","THE HIT LIST",False),
]
# title, artist, album, mood, secs, plays, views, video, trend_rank(0=none), cover, bpm, root, scale
SONGS = [
    ("drop dead","Olivia Rodrigo","The Hit List Sessions","party",192,4800000,0,False,1,"c-hitlist",104,57,"minor"),
    ("Patient Zero","Olivia Rodrigo","The Hit List Sessions","sad",205,3900000,0,False,2,"c-violet",92,55,"minor"),
    ("Die With A Smile","Bruno Mars","The Hit List Sessions","romance",251,7200000,0,False,3,"c-gold",82,53,"major"),
    ("Man I Need","Olivia Dean","The Hit List Sessions","feel-good",194,4100000,0,False,4,"c-mint",100,60,"major"),
    ("Choosin' Texas","Ella Langley","The Hit List Sessions","commute",218,2800000,0,False,0,"c-amber",96,55,"major"),
    ("Espresso","Sabrina Carpenter","The Hit List Sessions","party",175,6600000,0,False,5,"c-pink",118,57,"minor"),
    ("Birds of a Feather","Billie Eilish","The Hit List Sessions","chill",210,5900000,0,False,6,"c-ocean",105,52,"major"),
    ("A Bar Song (Tipsy)","Shaboozey","The Hit List Sessions","party",171,5400000,0,False,0,"c-amber",102,50,"major"),
    ("Tabassum - Batwara 1947 | Ali Fazal","Zee Music Company","Tabassum - Batwara 1947","romance",242,1200000,3700000,True,7,"c-rose",88,53,"major"),
    ("Kaafi Hai Na","Shae Gill",None,"chill",175,900000,1400000,True,0,"c-teal",84,57,"major"),
    ("Qasam | Coke Studio","Shae Gill",None,"romance",261,3300000,2900000,True,8,"c-night",90,55,"minor"),
    ("Barat Mere Aangan Mein","Bajao Bhakti",None,"feel-good",198,1100000,800000,True,0,"c-gold",98,60,"major"),
    ("Hukum (Jailer 2)","Anirudh Ravichander","Jailer 2 (Original Motion Picture Soundtrack)","energize",214,4600000,0,False,9,"c-red",128,50,"minor"),
    ("Kaavaalaa Nights","Anirudh Ravichander","Jailer 2 (Original Motion Picture Soundtrack)","party",196,3800000,0,False,0,"c-red",116,53,"minor"),
    ("A Beautiful Journey","RERN","A Beautiful Journey","chill",224,1600000,0,False,10,"c-sunset",86,57,"major"),
    ("Sunset Drive","RERN","A Beautiful Journey","commute",201,980000,0,False,0,"c-sunset",102,55,"major"),
    ("Aayi Nai","Pawan Singh",None,"party",187,5100000,4200000,True,11,"c-violet",122,53,"major"),
    ("Lofi Loft Session","Lofi Loft",None,"focus",243,760000,0,False,0,"c-focus",76,57,"minor"),
    ("Deep Focus Flow","Lofi Loft",None,"focus",268,640000,0,False,0,"c-focus",72,55,"minor"),
    ("Midnight Coffee","Chillhop Collective",None,"chill",232,820000,0,False,0,"c-chill",80,52,"major"),
    ("City Lights Drive","Feel-Good Band",None,"commute",189,730000,0,False,0,"c-commute",108,57,"major"),
    ("Pump-Up Anthem","Pulse",None,"energize",176,1500000,0,False,12,"c-energize",140,50,"minor"),
    ("Sunshine Indie","Indie Waves",None,"feel-good",204,690000,0,False,0,"c-feelgood",110,60,"major"),
    ("Boss Level","Pixel Hearts",None,"gaming",183,920000,0,False,0,"c-gaming",132,48,"minor"),
    ("Festival of Lights","Blue Note Ensemble",None,"hanukkah",219,410000,0,False,0,"c-hanukkah",94,57,"major"),
    ("Dance Floor Diaries","Party People",None,"party",181,2100000,0,False,0,"c-party",124,55,"major"),
    ("Bollywood Romance","Romantic Strings",None,"romance",236,1800000,0,False,0,"c-romance",84,53,"major"),
    ("Monsoon Tears","Sad Strings",None,"sad",247,560000,0,False,0,"c-sad",74,52,"minor"),
]
YOUTUBE_IDS = {
    "drop dead": ("78wrful9cVU", 224),
    "Die With A Smile": ("kPa7bsKwL-c", 251),
    "Espresso": ("51zjlMhdSTE", 175),
}
PLAYLISTS = [
    ("The Hit List","Olivia Langley, Olivia Dean, Bruno Mars and more","c-hitlist","THE HIT LIST","UNITED STATES",["drop dead","Patient Zero","Die With A Smile","Man I Need","Choosin' Texas","Espresso","Birds of a Feather","A Bar Song (Tipsy)","Aayi Nai","Hukum (Jailer 2)"]),
    ("Chill Vibes","Slow down and breathe","c-chill","CHILL","",["Midnight Coffee","Birds of a Feather","Kaafi Hai Na","A Beautiful Journey","Lofi Loft Session"]),
    ("Bollywood Romance","Romantic favourites","c-romance","ROMANCE","",["Tabassum - Batwara 1947 | Ali Fazal","Qasam | Coke Studio","Bollywood Romance","Die With A Smile"]),
    ("Pump-Up Mix","High-energy workout fuel","c-energize","PUMP-UP","",["Pump-Up Anthem","Hukum (Jailer 2)","Boss Level","Dance Floor Diaries","Aayi Nai"]),
]
class Command(BaseCommand):
    help = "Seed the demo music catalogue"
    def handle(self, *args, **opts):
        artists = {n: Artist.objects.get_or_create(name=n)[0] for n in ARTISTS}
        albums = {}
        for title, artist, css, text, is_new in ALBUMS:
            albums[title] = Album.objects.update_or_create(title=title, defaults={"artist": artists[artist], "cover_class": css, "cover_text": text, "is_new": is_new, "year": 2026})[0]
        songs = {}
        for title, artist, album, mood, secs, plays, views, video, rank, css, bpm, root, scale in SONGS:
            songs[title] = Song.objects.update_or_create(title=title, defaults={"artist": artists[artist], "album": albums.get(album) if album else None, "mood": mood, "duration_seconds": secs, "plays": plays, "views": views, "is_video": video, "is_trending": rank > 0, "trending_rank": rank or 99, "cover_class": css, "bpm": bpm, "root_note": root, "scale_type": scale})[0]
        for title, (yt_id, secs) in YOUTUBE_IDS.items():
            if title in songs:
                s = songs[title]
                s.youtube_id = yt_id
                s.thumbnail_url = f"https://i.ytimg.com/vi/{yt_id}/hqdefault.jpg"
                s.duration_seconds = secs
                s.save()
        for title, desc, css, text, tag, track_titles in PLAYLISTS:
            pl = Playlist.objects.update_or_create(title=title, owner=None, defaults={"description": desc, "cover_class": css, "cover_text": text, "tag": tag})[0]
            for i, t in enumerate(track_titles, 1):
                PlaylistSong.objects.update_or_create(playlist=pl, song=songs[t], defaults={"order": i})
        self.stdout.write(self.style.SUCCESS(f"Seeded {len(songs)} songs, {len(albums)} albums, {len(PLAYLISTS)} playlists."))
