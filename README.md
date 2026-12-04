# DRAAI

**Your library. Your network. Your control.**

**Play your own music on Sonos, IKEA Symfonisk, and Google Cast / Chromecast
speakers — from your Mac, with no cloud, no account, and no subscription.**

You have a folder of mp3s. You have a Sonos (or IKEA Symfonisk, which is
Sonos inside) speaker. Getting the first to play on the second should be
easy, and somehow every app that promises it is broken, paywalled, or both.
This is a tiny, dependency-free app that fixes that — pure Python standard
library, and you can even run it as one downloadable file (`draai.pyz`). It
runs on your Mac, finds your speakers on your Wi-Fi, and streams your files to
them directly — bit-perfect, at whatever quality your files are (320 kbps
mp3s, lossless FLAC, all of it).

It speaks to **Sonos / IKEA Symfonisk** and to **Google Cast / Chromecast**
devices, side by side — including a Chromecast Audio, which takes hi-res FLAC
(up to 96 kHz / 24-bit). Both show up together under Rooms. (Sonos and Cast
can't play *in sync with each other*, but each plays perfectly on its own.)

No Sonos account. No internet needed. Nothing leaves your home network —
except through *your own* yt-dlp, if you install it: importing a set from a URL
you paste, and showing an imported set's video while the full-screen view is
open (see [Privacy & security](#privacy--security)).

## What it looks like

*(A demo library with generated artwork — click any shot to open it full size.)*

Calm and consistent: one fixed teal accent, album-art thumbnails on every row,
and folder/artist groups you can collapse. It follows your macOS light/dark
setting — one click to override. The full-screen now-playing view (the ⛶ icon)
takes its colours from the album art and spins into a vinyl deck; press `A` for
twin VU meters or `S` for a spectrum analyzer — both modeled from the track's
audio analysis, never a fake signal.

<table>
  <tr>
    <td width="50%"><a href="docs/images/dark-home.png"><img src="docs/images/dark-home.png" alt="Home, dark theme"></a><br><sub><b>Home</b> · dark theme</sub></td>
    <td width="50%"><a href="docs/images/light.jpg"><img src="docs/images/light.jpg" alt="Home, light theme"></a><br><sub><b>Home</b> · light theme</sub></td>
  </tr>
  <tr>
    <td width="50%"><a href="docs/images/default-playing.png"><img src="docs/images/default-playing.png" alt="Full-screen now playing"></a><br><sub><b>Full-screen now playing</b> · coloured by the art</sub></td>
    <td width="50%"><a href="docs/images/turntable-playing.png"><img src="docs/images/turntable-playing.png" alt="Vinyl deck"></a><br><sub><b>Vinyl deck</b> · your artwork as the label</sub></td>
  </tr>
  <tr>
    <td width="50%"><a href="docs/images/vu-meter.jpg"><img src="docs/images/vu-meter.jpg" alt="Amplifier — twin VU meters"></a><br><sub><b>Amplifier</b> · twin VU meters (<code>A</code>)</sub></td>
    <td width="50%"><a href="docs/images/fft-meter.jpg"><img src="docs/images/fft-meter.jpg" alt="Spectrum analyzer"></a><br><sub><b>Spectrum</b> · analyzer (<code>S</code>)</sub></td>
  </tr>
  <tr>
    <td width="50%"><a href="docs/images/drive.png"><img src="docs/images/drive.png" alt="DRIVE — 80s arcade driving visualizer"></a><br><sub><b>DRIVE</b> · the music drives everything (<code>D</code>)</sub></td>
    <td width="50%"><a href="docs/images/car-nsx-white.png"><img src="docs/images/car-nsx-white.png" alt="Swappable cars"></a><br><sub><b>Swap the car</b> · drop-in sprites (<code>C</code>)</sub></td>
  </tr>
  <tr>
    <td width="50%"><a href="docs/images/songs-grouped-by-folder.png"><img src="docs/images/songs-grouped-by-folder.png" alt="Songs grouped by folder"></a><br><sub><b>Library</b> · grouped by folder</sub></td>
    <td width="50%"><a href="docs/images/queue.png"><img src="docs/images/queue.png" alt="The queue"></a><br><sub><b>Queue</b> · drag to reorder, play next</sub></td>
  </tr>
</table>

**Control it from your phone** — a QR code in the sidebar opens a slim remote on
any phone on your Wi-Fi: what's playing, transport, the queue (reorder, remove,
play next), and browse-and-add from your whole library.

<table>
  <tr>
    <td width="33%"><a href="docs/images/mobile-remote-home.jpg"><img src="docs/images/mobile-remote-home.jpg" alt="Phone remote — now playing"></a><br><sub>Now playing</sub></td>
    <td width="33%"><a href="docs/images/mobile-remote-browse.jpg"><img src="docs/images/mobile-remote-browse.jpg" alt="Phone remote — browse the library"></a><br><sub>Browse &amp; add</sub></td>
    <td width="33%"><a href="docs/images/mobile-remote-queue.jpg"><img src="docs/images/mobile-remote-queue.jpg" alt="Phone remote — the queue"></a><br><sub>The queue</sub></td>
  </tr>
</table>

## Why this exists

This project was born on an ordinary evening with a folder of mp3s, an
IKEA Symfonisk speaker, and the reasonable assumption that connecting the
two would be simple. It wasn't. Every existing route turned out to be a
workaround wearing a product's clothes:

**The official way.** The Sonos app can play a "Music Library" — if you
set up SMB file sharing on your Mac, get the permissions right, let it
index your collection, and re-index when it changes. A network-drive
ritual from another era, for playing a file that's sitting right there.

**The App Store apps.** A parade of third-party players that are broken,
abandoned, paywalled behind subscriptions, or quietly upload your music to
their cloud so they can stream it back to you. None of them just played
the folder.

**The mirroring apps.** These capture your Mac's entire audio output and
re-stream it with a delay — every notification ding included, seeking
broken, quality reduced. A screwdriver used as a hammer.

**The media servers.** Plex, Jellyfin, Logitech Media Server — genuinely
good software that answers a different question. Standing up a media
server with libraries, users, and transcoders to play mp3s on the speaker
three meters away is a lot of ceremony for a small wish.

The absurd part: Sonos speakers natively do exactly what's needed. You
hand them the address of an audio file on your network, and they play it
— that capability has been sitting in every unit all along. DRAAI is just
the missing polite conversation with your speaker: a small engine that
serves your files and asks the speaker to play them. No accounts, no
indexing, no cloud, no subscription. The way it arguably should have
worked out of the box.

## Quick start

**Using Homebrew?** That's the easiest way to install and keep it current:

```
brew install itsmesaskovic/draai/draai
brew services start draai      # runs in the background, starts at login
open http://localhost:8765
```

After that it's just `draai`: update with `brew upgrade draai`. ffmpeg comes along
for the visuals.

**Make it an app.** Open http://localhost:8765 once in Chrome and click
**Install DRAAI** in the address bar (in Safari: **File → Add to Dock**). From then on DRAAI sits in your Dock and Spotlight like any other
app. Typing `draai` in Terminal also opens it, and never starts a second copy. If an
older DRAAI is still running after an upgrade, `draai` stops it and opens the new one.

**Have [Herd](https://herd.laravel.com)?** Give DRAAI a proper local address:
`herd proxy draai http://127.0.0.1:8765 --secure`, then open https://draai.test.

**Without Homebrew:**

1. Click the green **Code** button → **Download ZIP**, and unpack it
   (or `git clone https://github.com/itsmesaskovic/draai.git`).
2. Open **Terminal** (press Cmd+Space, type "Terminal", press Enter).
3. Go into the folder and start it:

   ```
   cd ~/Downloads/draai-main   # or wherever you unpacked it
   python3 -m draai
   ```

   Prefer a single file? Download **`draai.pyz`** from the latest release
   and just run `python3 draai.pyz` from anywhere — no unzipping, still no
   install and no dependencies.

### What happens next

- The Terminal prints a short banner and keeps running — that's the engine;
  leave it open. Your browser opens the control panel at
  http://localhost:8765.
- Your speakers appear under **Rooms** within a few seconds — Sonos /
  Symfonisk and any Google Cast / Chromecast devices, side by side (first time
  on a new network can take a moment — there's a Rescan button).
- Under **Library**, click **＋ Add folder…** and pick your music folder.
  Your songs appear instantly; albums with embedded artwork get covers.
- Click a song and it plays on the speaker. Click the ⛶ icon in the player
  bar for the full-screen now-playing view — that view takes on the album's
  colors, and the record icon at its top switches to the vinyl deck.

Two things may happen on first run, both normal and both one-time:

- If your Mac has never used Python, macOS offers to install its developer
  tools. Click **Install** and wait a few minutes, then run the command again.
- macOS asks whether Python may **accept incoming network connections**.
  Click **Allow** — that's how the speakers fetch the music from your Mac.

Keep the Terminal window open while music plays (your Mac is the music
server). Press Ctrl+C in that window to quit.

## Not technical? Let your AI walk you through it

You don't need a GitHub account for any of this — the green **Code** button
→ **Download ZIP** works for everyone. And if the steps above feel foreign,
copy the block below and paste it into your AI assistant (Claude, ChatGPT,
Copilot — any of them). It will guide you through setup one step at a time:

```text
I want to set up DRAAI, a free open-source app that plays my own music
files on my Sonos / IKEA Symfonisk speakers, from this page:
https://github.com/itsmesaskovic/draai

I'm on a Mac and not very technical. Please walk me through it ONE step
at a time, waiting for me to confirm each step worked before the next.

The steps: (1) download the ZIP from the GitHub page (green "Code"
button, no account needed) and unzip it; (2) open Terminal, cd into the
unzipped folder (usually ~/Downloads/draai-main) and run:
python3 -m draai
(3) if macOS offers to install "command line developer tools", I should
accept and wait, then run the command again; (4) if macOS asks whether
Python may accept incoming network connections, I click Allow; (5) a
control panel opens in my browser — help me pick my speaker under Rooms
and add my music folder under Library; (6) if no speakers appear, check
I'm on the same Wi-Fi as the speakers, press Rescan, or add the speaker
by its IP address (shown in the Sonos app under Settings > System >
About My System); (7) only if I want extras: "brew install ffmpeg"
enables the waveform visuals, and "python3 -m draai --install-autostart" makes it start automatically at login.

If anything fails, ask me to paste the exact Terminal output and help me
fix it before moving on.
```

## Features

- Finds Sonos / Symfonisk speakers automatically (or add one by IP address)
- Also plays to **Google Cast / Chromecast** devices — auto-discovered on the
  same Wi-Fi, with hi-res FLAC (up to 96 kHz / 24-bit) to a Chromecast Audio
- A queue you can actually manage: drag to reorder, **Play next**, add whole
  albums or folders, multi-select songs (Cmd/Shift-click, or the Select button)
- Playlists saved as plain `.m3u` files in your music folder — no database,
  no cloud, readable by any player
- Light & dark theme — follows macOS automatically, one click to override
- Songs view can group by folder or artist, sort by title/artist/date added;
  folder headers show the full path on hover and open in Finder
- Long sets resume where you left off, even after restarting
- Full-screen visualizers: a cinematic now-playing view, twin VU meters
  (press `A`) and a spectrum analyzer (press `S`) — modeled from the track's
  audio analysis, never a fake signal
- **DRIVE** (press `D`): an 80s arcade driving scene where every element is
  driven by the music — the sun and tail lights pulse on detected beats, the
  road speed follows loudness and tempo, roadside palms are planted by the
  beat, and which side they grow on follows the stereo image
- Swap the car in DRIVE: three ship with it, and you can drop your own into a
  `cars/` folder as a small JSON file — no rebuild, no code (press `C`)
- Vinyl deck view: a spinning record with your artwork as the label
- Media keys: play/pause from your keyboard, artwork in macOS now-playing
- Library from one or many folders — add them with a built-in folder picker,
  no path-typing needed
- Library with search, real metadata from your files' tags, embedded album art
- Play, pause, skip, seek bar, shuffle, volume
- Queue: add songs, jump around, remove, clear
- Multi-room: group speakers to play in sync, per-room volume
- Real speaker EQ (bass / treble / loudness on the speaker itself)
- Sleep timer
- Phone remote: a QR code in the sidebar opens a slim remote on any phone on
  your Wi-Fi — control playback, manage the queue, and browse and add from
  your whole library
- Supports mp3, m4a/aac, flac, wav, aiff, ogg — streamed untouched, so
  lossless files play lossless

## Optional extras

Some features use [ffmpeg](https://ffmpeg.org). Install it once with
[Homebrew](https://brew.sh):

```
brew install ffmpeg
```

This enables the waveform / audio-analysis visuals.
Without it, the app works fine — those visuals simply stay off.

### A better beat detector (optional)

DRAAI has its own beat detection built in, in pure Python. It works, but it
gives up on some material — dense hardcore, live sets, anything where the
onsets are irregular — and then DRIVE's beat effects fall back to guessing
from the low end.

If you install a dedicated beat tracker, DRAAI finds it automatically and
uses it instead. Nothing is required and nothing changes if you skip this:

```
pipx install git+https://github.com/CPJKU/beat_this.git
pipx inject beat-this soundfile
```

Preference order is `beat_this` → `aubiotrack` → the built-in detector, and a
failure at any level quietly falls through to the next. `beat_this` is MIT and
actively developed; `aubio` (`brew install aubio`) also works and is smaller,
but is GPL and hasn't had a release since 2019 — DRAAI only ever invokes it as
a separate program, never links it, so DRAAI stays MIT either way.

**One thing worth knowing:** on first use `beat_this` downloads its model from
the authors' server. To avoid that, put the checkpoint at
`~/Library/Application Support/SonosMP3Player/beat_this.ckpt` and DRAAI passes
it directly — no download, and no unpickling of a file fetched over the wire.

### Start at login (optional)

To have DRAAI always running in the background — no Terminal window:

```
python3 -m draai --install-autostart
```

Then just open http://localhost:8765 whenever you want music.
Undo anytime with `--uninstall-autostart`.
Installed with Homebrew? Use `brew services start draai` instead.

### yt-dlp integration (optional, read this)

[yt-dlp](https://github.com/yt-dlp/yt-dlp) is a separate, widely used
open-source media downloader. This project does not include or bundle it.
Without it, DRAAI's sidebar explains what it's for and offers **Install
yt-dlp**, which runs `brew install yt-dlp` with your own Homebrew, only when
you click it and only in DRAAI on the Mac itself. Or install it yourself
(`brew install yt-dlp ffmpeg`). Once it's there, the app shows an import box: paste a link,
and yt-dlp saves the audio — with title, artist and cover art embedded —
into an `Imported` subfolder of your first library folder
(e.g. `~/Music/Imported/`). The library rescans automatically.

Sets imported this way remember where they came from. When one plays and you
open the full-screen view, DRAAI shows the set's video beside the waveform —
muted, in sync with your speakers — streamed straight from the source site.
Like the import, this reaches the internet; see
[Privacy & security](#privacy--security).

**Use this only for content you have the right to download**: your own
uploads, Creative Commons-licensed material, public-domain recordings, and
content whose owner permits it. Downloading — or streaming a set's video
through yt-dlp — may otherwise violate a website's terms of service and/or copyright law in your country. The
authors of this project do not endorse or encourage downloading copyrighted
content, and how you use your own yt-dlp installation is your responsibility
alone.

## Your own car in DRIVE

Three cars ship with DRIVE. Press `C` — or the car button in the DRIVE header —
to switch; your choice is remembered.

<table>
  <tr>
    <td width="33%"><a href="docs/images/car-delorean.png"><img src="docs/images/car-delorean.png" alt="DeLorean"></a><br><sub><b>DeLorean</b> · built in</sub></td>
    <td width="33%"><a href="docs/images/car-nsx-red.png"><img src="docs/images/car-nsx-red.png" alt="Honda NSX, red"></a><br><sub><b>NSX</b> · red</sub></td>
    <td width="33%"><a href="docs/images/car-nsx-white.png"><img src="docs/images/car-nsx-white.png" alt="Honda NSX, white"></a><br><sub><b>NSX</b> · white</sub></td>
  </tr>
</table>

Add your own by dropping a JSON file into:

```
~/Library/Application Support/SonosMP3Player/cars/
```

No rebuild, no code — reopen DRIVE and it appears in the picker. The format is
one character per pixel:

```json
{
  "name": "My Car",
  "w": 36, "h": 43,
  "flare": "9",
  "pal": { "0": "#0a0c10", "9": "#e8a020", "1": "#d81030" },
  "rows": ["....0111111", "…one string per row…"]
}
```

- `rows` is the **left half only** — it's mirrored at draw time, so the car is
  symmetric by construction and you draw half as many pixels. `"."` is
  transparent, and anything meant to sit on the centreline must reach the last
  column or the mirror leaves a seam.
- `pal` maps single characters to colours. `rgba(...)` works, and is how the
  glass and the ground shadow let the road show through.
- `flare` names the one palette key that pulses on the beat — the indicators.
  Keep it to a handful of pixels: point it at a large area and the whole car
  strobes instead of the lamps.

Files are validated on load; a malformed one is skipped rather than breaking the
mode. They're data, never code — the UI plots them as coloured rectangles, so
there is nothing executable in the path.

## The interface

The player is two parts: an engine (the `draai` package, run with `python3 -m
draai` or the single-file `draai.pyz`) and an interface. A basic interface is
built in, but DRAAI ships **the full interface** (`player_ui.html`) — a far
nicer one, with a synced visualizer, a full-screen mode, and guest access —
bundled inside the package. To tweak it live, drop your own `player_ui.html`
in the folder you run DRAAI from and it overrides the built-in one.

Want to build your own? The engine exposes a simple JSON API (`/api/...`) —
see the source — so anyone can design a front end without touching the
engine.

## Privacy & security

DRAAI's privacy isn't a promise you have to trust — it's a property you can
check. The whole app is small and dependency-free by design, so "nothing leaves
your home network" is something the code demonstrates rather than something a
policy asserts:

- **No cloud, no account, no telemetry** — there is no analytics, no update
  check, and no crash reporting anywhere in it.
- **No third-party code** — the engine is pure Python standard library, with no
  pip dependencies, ever. There's no supply chain that could read your library
  and send it somewhere.
- **The interface loads nothing from the internet** — no CDN, no web fonts, no
  external scripts. It works with the internet unplugged, so there's nothing to
  track you with. The one exception is the set video below.
- **Every connection stays on your LAN** — the engine only ever talks to your
  speakers, on your own network. The exceptions both need *your* yt-dlp: the
  import, which runs on a URL *you* paste, and the set video.
- **Set video, honestly** — when you open the full-screen view of a set imported
  with yt-dlp (or the next such set starts while it's open), your yt-dlp asks the source site (e.g. YouTube) for the video,
  and your browser streams it from there while you watch. That site sees your
  IP address and that you're watching that video, just as if you watched it
  there. Nothing else goes along: no account, no cookies, no library data.
  Without yt-dlp, or for music that has no source link, nothing is fetched.
  Details in
  [docs/technical/security-and-privacy.md](docs/technical/security-and-privacy.md).

Two automated tests enforce the two rules most easily broken by a future
change — "no pip dependency" and "the UI never phones home" — so a regression
fails the build instead of shipping.

Honest about the boundary: within your network DRAAI has **no authentication**
— anyone on your Wi-Fi can control playback and browse your library (that's
what makes the phone remote one-tap). Run it on a network you trust, like home
Wi-Fi, not open public Wi-Fi. The full picture — the egress inventory, threat
model, and how to verify it yourself — is in
[docs/technical/security-and-privacy.md](docs/technical/security-and-privacy.md),
and vulnerability reporting is in [SECURITY.md](SECURITY.md).

## Contributing

The engine is the `draai/` package — pure Python standard library, no pip
dependencies, ever. Keep the import graph clean (`state`/`constants` are
leaves; `server`/`__main__` are the roots) and run `python3 build.py` to
bundle it — package plus web UI — into the single distributable `draai.pyz`.
The test suite needs no speakers, network, or ffmpeg:

```
python3 tests/test_draai.py
```

## Troubleshooting

- **"No speakers found"** — Your Mac must be on the same Wi-Fi network as the
  speakers. Some routers block device discovery between devices; use *add by
  IP address* (find speaker IPs in the Sonos app under Settings → System →
  About My System).
- **My Chromecast doesn't appear** — Cast devices are found by mDNS on your
  local network. Make sure the Chromecast is on the same Wi-Fi, and that your
  router/firewall isn't blocking multicast (the same "AP isolation" setting
  that hides Sonos). Press Rescan; discovery can take a few seconds.
- **A track won't play on a Chromecast** — Chromecast plays FLAC, WAV, MP3 and
  AAC, but not AIFF or ALAC. Those files still play fine on Sonos.
- **Music stops when I close the laptop** — The speakers stream from your
  Mac, so the app must be running while music plays.
- **The song plays but shows no title/art** — That file has no embedded tags
  or artwork. Tag your files with any tagging tool and rescan.
- **Something else** — Open an issue in this repository.

## Fine print

This is an unofficial, independent project. It is not affiliated with,
endorsed by, or connected to Sonos Inc., Inter IKEA Systems B.V., Google LLC,
or YouTube. All trademarks belong to their respective owners. The software
controls speakers you own, on your own network, using their local network
interface, and is provided **"as is", without warranty of any kind** — see
[LICENSE](LICENSE).

## License

[MIT](LICENSE) — free to use, copy, modify, and share.
