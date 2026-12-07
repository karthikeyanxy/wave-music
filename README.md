# Wave - Music Website

A full music-streaming website built from a three-screen mobile template: Home (Music videos, New albums & singles, Trending), The Hit List playlist, and Explore mood tiles - rebuilt as one responsive website with a working player, search, accounts, likes and playlists.

Built with **Python Django, HTML/CSS/JavaScript and SQLite** as one integrated app (no separate frontend/backend to run).

## Features

- Home page with Music videos, New albums & singles, Trending and featured playlists
- The Hit List playlist page with Play / Shuffle and a track queue
- Explore page with 10 mood tiles (Chill, Commute, Energize, Feel good, Focus, Gaming, Hanukkah, Party, Romance, Sad), each opening a playable list
- Working bottom player: play/pause, next/previous, seek, volume, auto-advance
- Built-in preview synth: every demo track plays a distinct synthesized preview in the browser, so the player works with no audio files. Add a real MP3 to any song in the admin panel and the player will use it instead
- Live YouTube Music client (InnerTube, like InnerTune/Metrolist): live home shelves and Top songs, grouped live search (Songs / Videos / Albums / Playlists / Artists), live mood, playlist, album and artist pages — no manual song adding
- Real audio streaming proxied through Django (seek works), with YouTube's embed player as automatic fallback, a 12-second stall watchdog that switches a buffering stream to the embed player at the same position, and radio autoplay when a queue ends
- Metrolist-style player: synced lyrics (highlight + click-to-seek), queue panel with Play next / Add to queue, track downloads, sleep timer, 0.5x–2x speed, 5-band EQ with presets + normalize + skip-silence, Watch video toggle, and Dark/Black/Light themes with accent colors
- Sign in with Google + YouTube Music sync: liked songs, playlists, albums and artists sync into Wave (and likes sync back), through Google's OAuth device flow — no cookies, Wave never sees your password
- Offline catalogue fallback (`/offline/`, or `WAVE_YT_LIVE=0`): seeded songs, MP3 uploads and preview synth keep working when YouTube is unreachable
- Register / login, liked songs saved to your account, and your own playlists (use the + button on any song)
- Phone-friendly player: on small screens the player wraps to two rows so title, time, Lyrics, Queue and More all stay visible and tappable
- Album pages, playlist pages, mobile bottom navigation exactly like the template, desktop sidebar
- Django admin to add artists, albums, songs (with MP3 uploads) and playlists

## Run it

Needs Python 3.10 or newer. A virtual environment keeps Wave's
packages separate from your system Python (recommended):

```bash
# Windows (PowerShell)
py -m venv .venv
.venv\Scripts\Activate.ps1

# macOS / Linux
python3 -m venv .venv
source .venv/bin/activate
```

Then, on any platform:

```bash
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo
python manage.py runserver
```

Open http://127.0.0.1:8000/

On your phone (same Wi-Fi as the computer): run
`python manage.py runserver 0.0.0.0:8000`, find the computer's local
IP (`ipconfig` on Windows, `ifconfig`/`ip addr` on macOS/Linux), and
open `http://<that-IP>:8000/` in the phone browser.

Optional admin account (to add real songs/MP3s):

```bash
python manage.py createsuperuser
```

Then visit http://127.0.0.1:8000/admin/

## Add real MP3 songs

1. Create the admin account above, then open http://127.0.0.1:8000/admin/ and log in.
2. To add a brand-new song: **Music > Songs > Add song**. Fill in Title, Artist (use the + button to create one), Album (optional), Duration, Mood, then choose your file in **Audio file** and save.
3. To attach an MP3 to an existing demo song: open the song, choose the file in **Audio file**, save.
4. Play it on the site. An uploaded MP3 always wins: MP3 first, then YouTube, then the built-in preview synth.

MP3s are stored in the `media/songs/` folder next to `manage.py`. Keep that folder with the project when you move it.

## YouTube Music client (no manual song adding)

Wave works like the open-source GitHub clients InnerTune, Metrolist and
ViMusic: it talks to YouTube Music through **InnerTube**, the private API
the official apps use. Nothing is added by hand.

- **Home** loads live YouTube Music shelves plus a Top songs today list.
- **Search** runs live filtered searches: Songs, Videos, Albums,
  Playlists, Artists. Every song plays immediately.
- **Explore** shows live moods/genres and charts; mood, playlist, album
  and artist pages are fetched live when opened.
- **Playback** streams real audio. Django resolves the stream with
  yt-dlp and proxies it at `/api/stream/<video_id>/`, so play, seek and
  background playback work like a normal music app. If a stream is
  blocked, Wave falls back to the official YouTube embed player. If a
  stream stops making progress for 12 seconds while buffering (slow
  start, pause/resume during load, or a mid-song stall), a watchdog
  switches to the embed player at the same position instead of
  sitting silent; MP3 and preview-synth playback are never switched.
- **Radio**: when a queue ends, Wave fetches the YouTube Music radio
  queue (`/api/radio/<video_id>/`) and keeps playing.
- **Likes and playlists** save live songs automatically the first time
  you like or add them. Library shows them with your MP3 uploads.

No API key, account or sign-in is needed for public browsing and
playback. Requests use the YouTube Music web-client identity
(WEB_REMIX) over `www.youtube.com/youtubei/v1/...`, which stays
reachable on networks where `music.youtube.com` is blocked. Signing
in with Google (below) is optional and only adds your personal
library sync on top.

Settings (environment variables):

- `WAVE_YT_LIVE=0` forces the offline catalogue (seeded songs + MP3s).
  The offline catalogue is also the automatic fallback whenever
  YouTube is unreachable, and it lives at `/offline/`.
- `WAVE_YT_GL=IN` sets the charts/home region (default `IN`).
- `WAVE_STREAM_NOCHECK_CERT=1` only for networks whose TLS-inspecting
  proxy breaks Python certificate checks. Leave it off normally.

If playback suddenly breaks after a YouTube change, update yt-dlp
first: `pip install -U yt-dlp`. Stream resolution depends on it
tracking YouTube's player changes.

Honest limits: this is an unofficial client using YouTube's internal
API, for personal use, and there is no official public API for the
YouTube Music catalogue. Your personal library can still sync —
through the optional Google sign-in below, using your own Google
Cloud OAuth client — but YouTube Premium offline downloads stay
inside Google's own apps. Some tracks are region-blocked or
stream-blocked; those fall back to the embed player or show a
stream error.

### Optional: import into the offline catalogue

The old import page (`/import/youtube/`, any logged-in account) still
exists if you want specific songs saved into the offline catalogue:
paste a YouTube / YouTube Music link (easiest, no key), search
YouTube Music via ytmusicapi, or use the official Data API with a
`YOUTUBE_API_KEY` environment variable. Normal listening does not
need this page at all.

Playback priority everywhere: MP3 file first, then the YouTube Music
stream, then the embed fallback, then the built-in preview synth for
demo songs.

## Deploying beyond your laptop

Local runs need zero configuration. For any public deployment, set
`DJANGO_SECRET_KEY` to a long random value and `DJANGO_DEBUG=0` in the
environment first — the built-in secret key is a labelled demo key.
If the site is reached through an HTTPS tunnel or a real domain, also
set `WAVE_CSRF_TRUSTED_ORIGINS` to that origin (comma-separated for
several) so form POSTs are accepted.

## Metrolist-style features

Wave's player now includes the everyday features Metrolist users expect:

- **Synced lyrics** — the Lyrics button opens line-by-line lyrics that
  highlight and scroll with the song (sourced from LRCLIB, with YouTube
  Music's own lyrics as a fallback). Click a line to jump to it.
- **Queue** — the Queue button lists what's playing and what's next.
  Click to jump, drag to reorder, × to remove. Every song's "+" menu
  also has **Play next** and **Add to queue**.
- **Downloads** — the "+" menu (or Options → Download) saves a track's
  audio file to your device for offline listening.
- **Sleep timer** — Options → Sleep timer: end of track, or 5–60 minutes.
- **Speed control** — 0.5x–2x playback speed with pitch preserved.
- **Equalizer & effects** — 5-band EQ with presets (Bass boost, Treble,
  Vocal, Electronic), volume normalization, and skip-silence. These apply
  to streamed and MP3 playback; video (embed) playback keeps YouTube's
  own audio.
- **Watch video** — Options → Watch video switches the current track to
  its YouTube video; click again to return to audio streaming.
- **Themes** — Dark, Black, and Light themes plus accent colors
  (Options → Theme / Accent), remembered between visits.

Account sign-in and library sync are included too, but done the
clean way — through Google's official OAuth device flow, not the
session cookies some clients copy (see the next section). Not
included, by design: Listen Together rooms (they need a realtime
server beyond a single Django app) and crossfade (it risks the
verified stream/embed fallback chain).

## Sign in with Google + YouTube Music sync

Wave can sign you in with your Google account and sync your real
YouTube Music library — liked songs, playlists, albums and artists —
the same way Metrolist does, but through Google's official OAuth
device flow instead of cookies. Wave never sees your Google password.

One-time setup (about 3 minutes, free):

1. Open Google Cloud Console and create a project.
2. Enable **YouTube Data API v3** (APIs & Services → Library).
3. Configure the **OAuth consent screen** (External; add your own
   Google account as a test user).
4. Create an **OAuth client ID** of type **TVs and Limited Input
   devices** (Credentials → Create credentials).
5. In Wave, open **Connect YouTube Music**, paste the client ID and
   secret, press **Continue with Google**, and enter the code Google
   shows on its sign-in page.

After connecting:

- Your liked songs and playlists are imported into Wave's library.
- The Library page shows your live YT Music playlists, liked songs,
  albums and artists; Home gains a personalized Quick picks shelf.
- Liking a song in Wave also likes it on YouTube Music, and any
  song's "+" menu can add it to your YouTube Music playlists.
- **Sync now** re-imports; **Disconnect** deletes the token.

Privacy: the OAuth token is stored only in `media/private/` on this
machine (excluded from git and from the zip). The client ID/secret are
stored in the local database, or set `GOOGLE_OAUTH_CLIENT_ID` /
`GOOGLE_OAUTH_CLIENT_SECRET` environment variables instead. This is an
unofficial client for personal use; Google may rate-limit or change
access, and using it should comply with YouTube's Terms of Service.

One Google rule to know: while your OAuth consent screen's publishing
status is **Testing**, Google expires the refresh token after **7
days**, so sync will stop working until you reconnect (Library →
Continue with Google again — your synced songs stay). To avoid the
weekly reconnect, publish the consent screen to **Production** in
Google Cloud Console (Audience → Publish app); for personal use you
can ignore the "unverified app" warning and continue via Advanced →
Go to your project name.

If sign-in fails, the Connect page shows Google's exact reason. The
common ones:

- **"Access blocked" / app not verified / access_denied** — your
  Google account is not a test user yet. In Google Cloud Console:
  APIs & Services → OAuth consent screen → Audience → add your own
  account under Test users, then try again with that same account.
- **invalid_client / "Google rejected the OAuth client"** — the
  client ID/secret are mistyped, or the client type is not **TVs and
  Limited Input devices**. Re-copy both values from Credentials.
- **API disabled / "has not been used in project"** — enable
  **YouTube Data API v3** in the same project (APIs & Services →
  Library), wait a minute, retry.
- **Code expired** — device codes are short-lived; press Continue
  with Google again for a fresh code and enter it promptly at
  google.com/device.
- **Signed in, but account lookup failed** — open
  music.youtube.com once with that account so a YouTube Music
  profile exists, then use Sync now in the Library.
