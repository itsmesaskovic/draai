"""Set video: resolve a set's source link to direct video streams via the
user's own yt-dlp (optional; `-J`, metadata only, nothing downloaded).

YouTube paces one open-ended download of a video-only stream to about 1.75x
its average bitrate, which a busy 1440p60 passage outruns, so the browser
stalls. For googlevideo streams the browser therefore plays a local URL
(`/api/video/stream/<track id>/<stream id>`) and `VideoStream` fetches the
bytes in bounded Range chunks, which arrive at full line speed. Only streams
the engine resolved itself are fetched: the browser never passes a URL."""
import http.client
import json
import re
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from draai.media import find_tool
from draai.state import state_lock, tracks_by_id


VIDEO_TIMEOUT = 30         # seconds for one yt-dlp metadata request
DEFAULT_TTL = 3600         # cache lifetime when stream URLs carry no expire=
EXPIRE_MARGIN = 300        # stop serving URLs this long before they expire

CHUNK = 10 * 1024 * 1024   # bytes per upstream request (open-ended ones are throttled)
READ_SIZE = 64 * 1024      # bytes handed to the browser at a time
UPSTREAM_TIMEOUT = 15      # seconds for one upstream connect/read
STREAM_HOSTS = (".googlevideo.com",)   # the only hosts the engine fetches video from
USER_AGENT = "Mozilla/5.0"
_ID_RE = re.compile(r"[A-Za-z0-9_.-]{1,40}$")

_cache = {}                # tid -> (streams, expires_at)
_locks = {}                # tid -> Lock, so concurrent requests run yt-dlp once
_cache_lock = threading.Lock()


class VideoError(Exception):
    """A human sentence for the UI plus the HTTP status to send with it."""

    def __init__(self, message, status):
        super().__init__(message)
        self.status = status


def _size_of(f, url):
    """Byte size from yt-dlp's filesize, else the URL's clen=, else None."""
    n = f.get("filesize")
    if type(n) is int and n > 0:
        return n
    for v in urllib.parse.parse_qs(urllib.parse.urlsplit(url).query).get("clen", []):
        if v.isdigit() and int(v) > 0:
            return int(v)
    return None


def _streams_from(info):
    out = []
    for f in info.get("formats") or []:
        if not isinstance(f, dict):
            continue
        h = f.get("height")
        if (f.get("vcodec") in (None, "none") or f.get("acodec") not in (None, "none")
                or f.get("protocol") != "https" or type(h) is not int or h <= 0
                or not isinstance(f.get("url"), str)):
            continue
        fps = f.get("fps")
        fid = f.get("format_id")
        out.append({"url": f["url"], "height": h,
                    "fps": int(fps) if isinstance(fps, (int, float)) else 0,
                    "vcodec": str(f["vcodec"]), "ext": str(f.get("ext") or ""),
                    "id": fid if isinstance(fid, str) and _ID_RE.match(fid) else None,
                    "size": _size_of(f, f["url"])})
    out.sort(key=lambda s: s["height"], reverse=True)
    for i, s in enumerate(out):     # stable ids: yt-dlp's format id, else the position
        if s["id"] is None:
            s["id"] = "n%d" % i
    return out


def _expires_at(streams):
    exps = []
    for s in streams:
        for v in urllib.parse.parse_qs(urllib.parse.urlsplit(s["url"]).query).get("expire", []):
            if v.isdigit():
                exps.append(int(v))
    return min(exps) - EXPIRE_MARGIN if exps else time.time() + DEFAULT_TTL


def video_streams(tid, stale_url=None):
    """Direct video-only https streams for a set, tallest first. Raises VideoError.
    stale_url: a stream URL that just failed upstream; if the cache still holds
    it, ask yt-dlp again (once per expiry, however many requests notice)."""
    with state_lock:
        t = tracks_by_id.get(tid)
        url = (t or {}).get("source_url") or ""
    if not url:
        raise VideoError("This set has no video link.", 404)
    with _cache_lock:
        lock = _locks.setdefault(tid, threading.Lock())
    with lock:
        with _cache_lock:
            hit = _cache.get(tid)
        if hit and stale_url and any(s["url"] == stale_url for s in hit[0]):
            hit = None
        if hit and time.time() < hit[1]:
            return hit[0]
        ytdlp = find_tool("yt-dlp")
        if not ytdlp:
            raise VideoError("Install yt-dlp to see set videos.", 404)
        try:
            proc = subprocess.run([ytdlp, "-J", "--no-playlist", "--", url],
                                  capture_output=True, timeout=VIDEO_TIMEOUT)
            if proc.returncode != 0:
                raise ValueError("yt-dlp exit %d" % proc.returncode)
            info = json.loads(proc.stdout.decode("utf-8", "replace"))
            if not isinstance(info, dict):
                raise ValueError("unexpected yt-dlp output")
            streams = _streams_from(info)   # odd shapes (formats: 5, NaN fps) raise here
        except (OSError, ValueError, TypeError, OverflowError, subprocess.TimeoutExpired):
            raise VideoError("Couldn't load the video for this set.", 502)
        if not streams:
            raise VideoError("No video stream was found for this set.", 404)
        with _cache_lock:
            _cache[tid] = (streams, _expires_at(streams))
        return streams


def streamable(url):
    """True for an https URL on a host the engine streams video from."""
    try:
        p = urllib.parse.urlsplit(url)
        host = (p.hostname or "").lower()
    except ValueError:
        return False
    return p.scheme == "https" and any(host.endswith(h) for h in STREAM_HOSTS)


def public_streams(tid):
    """The streams as /api/video shows them: googlevideo ones point at the engine
    (/api/video/stream/<tid>/<id>), others keep their direct URL."""
    out = []
    for s in video_streams(tid):
        url = ("/api/video/stream/%s/%s" % (urllib.parse.quote(tid, safe=""), s["id"])
               if streamable(s["url"]) else s["url"])
        out.append({"url": url, "height": s["height"], "fps": s["fps"],
                    "vcodec": s["vcodec"], "ext": s["ext"]})
    return out


class _SafeRedirect(urllib.request.HTTPRedirectHandler):
    """Follow a redirect only while it stays on an https video host."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not streamable(newurl):
            raise urllib.error.HTTPError(req.full_url, code, "redirect off the video host",
                                         headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_opener = urllib.request.build_opener(_SafeRedirect)   # no cookie jar, no Referer


def _real_urlopen(req, timeout=None):
    return _opener.open(req, timeout=timeout)


_urlopen = _real_urlopen   # tests swap this for an in-memory upstream

_UNAVAILABLE = "Couldn't load the video for this set."


def _stream_source(tid, sid, stale_url=None):
    for s in video_streams(tid, stale_url=stale_url):
        if s["id"] == sid and streamable(s["url"]):
            return s
    raise VideoError("This video stream isn't available any more.", 404)


def _total_of(resp):
    m = re.match(r"bytes \d+-\d+/(\d+)$", (resp.headers.get("Content-Range") or "").strip())
    return int(m.group(1)) if m else None


class VideoStream:
    """Bytes [start, end] of one resolved googlevideo stream, fetched upstream in
    CHUNK-sized Range requests. The constructor opens the first chunk, so every
    failure that can still become a clean HTTP error surfaces as VideoError
    before the caller sends headers. status 416 carries .total (None if unknown)."""

    def __init__(self, tid, sid, start=0, end=None, suffix=None):
        self.tid, self.sid = tid, sid
        self.src = _stream_source(tid, sid)
        size = self.src["size"]
        if suffix is not None:
            if not size:
                raise self._unsatisfiable(None)
            start, end = max(0, size - suffix), size - 1
        if size and start >= size:
            raise self._unsatisfiable(size)
        self.start = start
        want_end = self._chunk_end(start, end if end is not None else (size - 1 if size else None))
        self._resp = self._open(start, want_end)
        total = _total_of(self._resp) or size
        if total is None:
            self.close()
            raise VideoError(_UNAVAILABLE, 502)
        self.total = total
        self.end = min(end if end is not None else total - 1, total - 1)
        ctype = (self._resp.headers.get("Content-Type") or "").split(";")[0].strip()
        self.ctype = ctype if ctype.startswith("video/") else (
            "video/webm" if self.src["ext"] == "webm" else "video/mp4")
        self._first_end = want_end

    @staticmethod
    def _unsatisfiable(total):
        e = VideoError("That part of the video isn't there.", 416)
        e.total = total
        return e

    @staticmethod
    def _chunk_end(pos, end):
        last = pos + CHUNK - 1
        return last if end is None else min(end, last)

    def _open(self, a, b):
        """One upstream request for bytes a..b; re-resolves an expired link once."""
        for attempt in (0, 1):
            url = self.src["url"]
            req = urllib.request.Request(url, headers={"Range": "bytes=%d-%d" % (a, b),
                                                       "User-Agent": USER_AGENT})
            try:
                resp = _urlopen(req, timeout=UPSTREAM_TIMEOUT)
                if resp.status == 206 or (resp.status == 200 and a == 0):
                    return resp
                resp.close()
                raise ValueError("upstream ignored the range")
            except urllib.error.HTTPError as e:
                try:
                    e.close()
                except Exception:     # an HTTPError without a body has nothing to close
                    pass
                if e.code == 416:
                    raise self._unsatisfiable(self.src["size"])
                if attempt == 0 and e.code in (403, 404, 410):
                    self.src = _stream_source(self.tid, self.sid, stale_url=url)
                    continue
                raise VideoError(_UNAVAILABLE, 502)
            except (OSError, ValueError, http.client.HTTPException):
                if attempt == 0:
                    continue                 # a network hiccup: try once more
                raise VideoError(_UNAVAILABLE, 502)
        raise VideoError(_UNAVAILABLE, 502)

    def chunks(self):
        """Yield the bytes start..end. Raises VideoError mid-stream if upstream is
        gone for good; closing the generator closes the upstream request."""
        pos, resp, chunk_end = self.start, self._resp, self._first_end
        self._resp = None
        try:
            while pos <= self.end:
                if resp is None:
                    chunk_end = self._chunk_end(pos, self.end)
                    resp = self._open(pos, chunk_end)
                got = False
                while pos <= min(chunk_end, self.end):
                    try:
                        data = resp.read(min(READ_SIZE, min(chunk_end, self.end) - pos + 1))
                    except (OSError, ValueError, http.client.HTTPException):
                        data = b""
                    if not data:
                        break
                    got = True
                    pos += len(data)
                    yield data
                resp.close()
                resp = None
                if not got and pos <= self.end:
                    raise VideoError(_UNAVAILABLE, 502)   # a fresh request gave nothing
        finally:
            if resp is not None:
                resp.close()

    def close(self):
        if self._resp is not None:
            self._resp.close()
            self._resp = None
