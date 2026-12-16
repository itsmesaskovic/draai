# Security & privacy

> DRAAI's privacy is an **architectural property, not a policy promise**. There
> is no cloud, no account, and no telemetry; the engine imports only the Python
> standard library (no supply chain); the web UI ships nothing from the
> internet; and every network connection the engine makes targets a device on
> your own LAN. Two tests keep those invariants true on every push. Bytes
> deliberately leave your network in two ways: your own yt-dlp, on a URL you
> paste, and the set video — while the full-screen view shows a set that has a
> source link, the browser streams that set's video from its source site (see
> "Set video" below). Within your LAN, DRAAI trusts your network — it has no authentication.

## Purpose

Most apps ask you to *trust* a privacy promise. DRAAI is small and
dependency-free enough that you can *verify* it instead. This doc is the audit
map: what leaves your machine (and what can't), the exact egress points in the
code, the trust boundary we assume, and the CI guards that stop a future change
from quietly breaking any of it.

## Where it lives

- `draai/backends.py` — Sonos discovery (SSDP) and control (SOAP over HTTP)
- `draai/cast.py` — Google Cast discovery (mDNS) and control (CASTV2 over TLS)
- `draai/media.py` — a UDP "which interface am I on" probe
- `draai/deletion.py` — the guard and path checks on `POST /api/delete`
- `draai/__main__.py` — the listening socket bind
- `ui/` — the served interface (assembled by `draai/ui.py`)
- `tests/test_draai.py` — `test_engine_imports_only_stdlib`,
  `test_ui_loads_nothing_from_the_internet`, `test_delete_guard_rejects`,
  `test_delete_refuses_outside_folders`
- `.github/workflows/tests.yml` — runs the suite on every push and PR

## The guarantees

**No supply chain.** The engine is pure Python standard library — no
`requirements.txt`, no pip install, no transitive packages (`CLAUDE.md` rule 1).
The entire trust surface is the code in this repo plus the Python stdlib plus
your OS. There is no third-party package in the import graph that could read
your library and phone home, and no dependency that can be swapped out from
under you. `test_engine_imports_only_stdlib` walks every `import` in `draai/`
and fails the build if any resolves to a non-stdlib module.

**No egress to the internet.** Every outbound connection the engine opens
targets a device on your local network. The complete inventory:

| Where | What | Target |
|---|---|---|
| `backends.py:46` | SSDP `M-SEARCH` (Sonos discovery) | multicast `239.255.255.250:1900` (LAN) |
| `backends.py:194` | SOAP control (`SetAVTransportURI`, queue, volume, …) | `http://<speaker-ip>:1400` (LAN) |
| `cast.py:142` | mDNS query (Cast discovery) | multicast `224.0.0.251:5353` (LAN) |
| `cast.py:228` | CASTV2 control | TLS to `<cast-ip>:8009` (LAN) |
| `media.py:14` | UDP interface probe¹ | `connect((<speaker-ip>, 1400))` (LAN, no bytes sent) |

¹ Connecting a UDP socket doesn't transmit anything — it's the standard trick
for asking the OS which local IP would route to the speaker, so the engine can
put a reachable address in the media URLs it hands the speaker.

There is no analytics endpoint, no update check, and no crash reporting
anywhere in the tree.

**The UI loads nothing external.** The served interface is one self-contained
offline document: all CSS and JS inline, no CDN, no web fonts, no external
scripts or stylesheets. Every request the browser makes is a relative
`/api/...` call to your own engine — except the set video: while the
full-screen view shows a set with a source link, its `<video>` streams from the
URL `/api/video` returned at runtime: for YouTube that is the engine's own
`/api/video/stream/...`, for other sites the CDN URL (see "Set video" below). So there is
nothing to track you with, and the panel works with the internet unplugged
(no video then; the cover stays). `test_ui_loads_nothing_from_the_internet`
asserts the assembled UI contains no `https://`, no `@import`/`<link>`/external
`src`, and only relative `fetch()` targets.

**Local storage only.** Preferences (`config.json`), resume positions
(`positions.json`), time listened per track (`listening.json`), and the analysis cache live on your disk under
`~/Library/Application Support/SonosMP3Player/`. Nothing syncs anywhere. The UI
deliberately uses no `localStorage`/`sessionStorage` either — preferences round-trip
through the engine so there's a single, local source of truth.

**Egress via optional tools you install.** DRAAI's own code opens no internet
connection — the inventory above is complete for the engine as shipped. Two
*optional* tools can reach beyond the LAN (three uses, below). Neither is
installed by default or bundled: DRAAI detects them at runtime with
`find_tool()` and the core player works without them. Only the features
built on them need them — yt-dlp for import and for set video, `beat_this`
for the better beat detector.

| Tool | When it reaches out | Notes |
| --- | --- | --- |
| `yt-dlp` | You paste a URL and press import | User-initiated per request. `CLAUDE.md` rule 4 — no site-specific downloader code ships here. |
| `yt-dlp` (set video) | You open the full-screen view of a set that has a source link, or the next set with a link starts while it is open | One metadata request (`-J`, nothing downloaded) to the source site via `GET /api/video`, cached per set until its stream links expire. While you watch, the engine fetches a YouTube video from `*.googlevideo.com` in 10 MiB Range chunks for the browser (`/api/video/stream/<id>/<format>`); other sites' video the browser streams straight from their CDN. |
| `beat_this` | First analysis of a track, to fetch its model **once** | Not per-request and not visible in the UI, so it is called out here explicitly. Avoid it entirely by placing the checkpoint at `<config>/beat_this.ckpt` — DRAAI then passes `--model <path>` and the download path never runs. |

The `beat_this` case is the one worth stating plainly, because it is the only
egress in DRAAI that is not tied to something the user does or has open (set
video is tied to the open full-screen view, including when the next set starts
on its own while it is open). It is a model
download from the authors' server, unauthenticated and without a checksum. On
torch < 2.6 that file is unpickled, which is arbitrary code execution if the
server or the transport is ever compromised; on torch >= 2.6 `weights_only`
defaults to true and the risk is limited to a corrupt model. Pinning a local
checkpoint removes the question either way, and is what the README recommends.

**Set video (the one exception to rule 3's "nothing leaves").** A set imported
with yt-dlp carries its source link in its tags. When you open the full-screen
view of such a set, the engine runs your own yt-dlp once (`draai/video.py`,
argv list, no shell, `--` before the URL) to ask the source site for the
set's video streams. While you watch, a YouTube video's bytes come through
the engine: the browser plays `/api/video/stream/<track id>/<format id>`, and
the engine fetches that stream from `*.googlevideo.com` in bounded 10 MiB
Range requests (one open-ended request is throttled to ~1.75x the average
bitrate, which busy 1440p60 passages outrun). Other sites' video the browser
plays directly from that site's CDN. So the source site sees your IP and that
you are watching that video — the same as watching it there. Nothing else is
sent: no account, no cookies, no library data, and no `Referer` (the engine's
fetch sends none; for direct CDN playback the UI's
`<meta name="referrer" content="no-referrer">` keeps the engine's LAN address
out of the request). The stream route is not a proxy: it takes no URL, only a
track id and a format id the engine resolved itself with yt-dlp; it fetches
only https `*.googlevideo.com` URLs (redirects elsewhere are refused); signed
stream URLs are never logged and never sent to the browser. An expired link
(403/404/410) is re-resolved with yt-dlp once, then the error is a sentence. Without yt-dlp installed, or
for a set without a source link, nothing happens. The link itself never
leaves the engine only as yt-dlp's argument and in `/api/track_info` (the
song-info dialog shows it as a link); `/api/tracks` only exposes `has_video`. `CLAUDE.md` rule 3 records this exception.

Neither tool changes the guarantee for a default install: **with nothing
optional installed, no DRAAI process ever contacts the internet.**

**Permanent delete is local-only.** `POST /api/delete` removes music files
from disk for good — there is no Trash. The Songs row trash button uses the same endpoint and the same local-only check. It is the one endpoint that is *not*
open to the LAN: `deletion.delete_allowed()` runs before the request body is
even read, and every check must hold or the engine answers 403 with
"Deleting only works in DRAAI on this Mac.":

- the TCP peer is loopback (`127.0.0.1`, `::1` or `::ffff:127.0.0.1`), so the
  phone remote and anyone else on the LAN can't reach it;
- the `Host` header names `localhost`, `127.0.0.1` or `::1` (port stripped),
  which defeats DNS rebinding — a rebound hostname still sends its own `Host`;
- the `Origin` header, when present, is exactly `http://localhost:<port>`,
  `http://127.0.0.1:<port>` or `http://[::1]:<port>`, so another web page open
  in your browser can't fire a cross-site delete;
- `Content-Type` starts with `application/json`, which a plain HTML form or a
  "simple" cross-origin `fetch` can't send without a CORS preflight (and the
  engine answers no preflight).

Past the guard, `deletion.delete_tracks()` re-checks each id: it must still be
a library track, it must not be `PLAYING`/`TRANSITIONING` on any speaker
(asked fresh, once per request), and `os.path.realpath()` of its file must lie
inside the realpath of one of your configured music folders — a symlink in the
library that points elsewhere is refused, never followed. Only then is the
file removed, along with its resume position, time listened, track info and
cached analysis. At most 500 ids per request; a repeated id is handled once.

Two limits worth knowing. The "is it playing" check fails open: a speaker
that can't be reached is skipped, so a set playing on it can still be deleted.
And the inside-the-folders check is only as narrow as your folders: a library
folder of `/` or `~` makes everything under it deletable.

**Installing yt-dlp is local-only too.** Without yt-dlp the sidebar offers
"Install yt-dlp". `POST /api/install_tools` runs `brew install` for exactly
the missing tools (yt-dlp, and ffmpeg if absent), in the background, behind
the same `delete_allowed()` guard (403 "Installing only works in DRAAI on this
Mac."). The UI only shows the button on a loopback host. Homebrew downloads
from the internet; that happens only on this click. It runs with
`HOMEBREW_NO_AUTO_UPDATE`, and with `HOMEBREW_NO_INSTALL_CLEANUP` so an upgraded
dependency can't remove the Python the running engine uses. Without Homebrew
the card shows the command instead. One side effect of the Host check: behind
a proxy such as Herd's `https://draai.test`, Delete and Install refuse (Host is
not loopback); use `http://localhost:8765` for those.

## Threat model

**What this design defends against:** your listening habits, library contents,
or file paths being sent to the project's authors or any third party. It can't
happen because there is no code that sends them anywhere, no dependency that
could, and no external asset in the UI that could beacon.

**What it trusts:** your local network. DRAAI is built for a home Wi-Fi where
you trust the other devices — the same assumption the Sonos app makes.

## Boundaries (the honest limits)

A credible security doc names what it does *not* do. All three below are
consequences of the "trusted home LAN" model:

- **No authentication on the API, the phone remote, or `/media`.** Anyone who
  can reach the engine on your LAN can control playback, browse your library,
  and fetch your files (but not delete them — `/api/delete` is loopback-only,
  see above). This is what makes the QR remote frictionless; it also
  means the trust boundary is your network, not a login.
- **The server binds `0.0.0.0`** (`__main__.py:96`) — all interfaces. It has to:
  Sonos and Cast devices fetch the media *from* your Mac, so the socket must be
  reachable on the LAN, not just `localhost`.
- **Media is served over plain HTTP** on the LAN, unencrypted, because Sonos
  requires an HTTP URL with Range support (see `http-and-media.md`). It never
  touches the internet, but it isn't encrypted in transit on your LAN.

**Practical implication:** run DRAAI on a network you trust (home Wi-Fi). On an
open or shared network (a café, a hotel), don't expose it — others on that
network could reach the API.

**Not built (a deliberate non-goal, for now):** an optional access token /
shared secret on the API and remote, for people who want to run on a less
trusted network. It would harden the LAN-access axis at the cost of the
zero-friction guest remote, so it's a future opt-in feature rather than a
default. Raise an issue if you want it.

## How the invariants are guarded (CI)

The properties most easily broken by a well-meaning future change — "no pip
dependency", "the UI never phones home" and "only this Mac can delete files" —
are enforced by tests, not just by convention in `CLAUDE.md`:

- **`test_engine_imports_only_stdlib`** — parses every `draai/*.py`, collects
  its imports, and fails if any resolves outside the standard library. Adding a
  third-party package turns the suite red.
- **`test_ui_loads_nothing_from_the_internet`** — assembles the UI and asserts
  no external asset references and only local `fetch()` targets.
- **`test_delete_guard_rejects`** / **`test_delete_refuses_outside_folders`** —
  over HTTP, a foreign `Origin`, a foreign `Host` or a non-JSON `Content-Type`
  gets a 403 and the file survives. A non-loopback peer, a missing `Host` and
  `Origin: null` are checked against `delete_allowed()` directly (the test
  server can only be reached over loopback), which must return the 403
  sentence. A library symlink pointing outside the music folders is refused
  and its target survives.

All of them run in `.github/workflows/tests.yml` on every push and PR, so a regression
is caught before it can ship in a `draai.pyz`.

## Verify it yourself

You don't have to take this doc's word for it:

1. `grep -rn "urlopen\|urllib.request\|socket\|create_connection" draai/` — every
   hit is a LAN target from the table above.
2. There is no `requirements.txt` / `pyproject` dependency list and no
   `pip install` step anywhere — `python3 -m draai` runs on a stock interpreter.
3. Run it behind an outbound-connection monitor (Little Snitch, `lsof -i`, or
   your router) and watch: you'll see traffic only to your speakers, plus
   whatever *your* yt-dlp does when *you* paste a link.
4. Read the whole engine. It's a few thousand lines of stdlib Python — a
   readable afternoon, not a black box.

## References

- `CLAUDE.md` — rules 1 (stdlib-only), 3 (no cloud/accounts/telemetry), 4 (yt-dlp)
- [architecture.md](architecture.md) — storage paths, threading, the bind, `_load_ui`
- [http-and-media.md](http-and-media.md) — the `/api` surface, `/media` Range serving, why HTTP
- [google-cast.md](google-cast.md) — the TLS CASTV2 transport
- `tests/test_draai.py` — the guard tests above
