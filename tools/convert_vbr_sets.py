#!/usr/bin/env python3
"""Convert long VBR mp3 sets in the DRAAI library to 320 kbps CBR, in place.

Why: speakers (Sonos, Cast's Chromium) guess a seek's byte offset in a VBR
mp3 from its coarse Xing TOC and land 5-15 s away from the time they report,
so DRAAI's waveform, beat grid and video drift from the audio after a seek.
In a CBR file time maps linearly to bytes. New yt-dlp imports are CBR
already; this fixes the sets imported before that.

The path stays the same, so the track id (and with it the analysis cache,
resume positions, playlists, listening history) stays valid. Originals are
copied to a backup folder first; this script never deletes them.

    python3 tools/convert_vbr_sets.py            # dry run: list what would change
    python3 tools/convert_vbr_sets.py --apply    # convert

Stdlib only; uses your own ffmpeg.
"""
import collections
import hashlib
import json
import mmap
import os
import shutil
import struct
import sys
import urllib.parse
import urllib.request

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

KBPS = (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320)
SAMPLE_RATES = (44100, 48000, 32000)
SAMPLES_PER_FRAME = 1152
SYNC_SEARCH = 65536          # give up after this many bytes without a frame

FrameStats = collections.namedtuple("FrameStats", "frames sample_rate bitrates")
Candidate = collections.namedtuple("Candidate", "path folder seconds size kind")


# ----------------------------------------------------------------------------
# mp3 frames and headers (MPEG-1 Layer III, which is what LAME/yt-dlp write)
# ----------------------------------------------------------------------------

def audio_start(f):
    """Offset just past the ID3v2 tag (0 without one)."""
    f.seek(0)
    head = f.read(10)
    if len(head) == 10 and head[:3] == b"ID3":
        size = (head[6] << 21) | (head[7] << 14) | (head[8] << 7) | head[9]
        return 10 + size + (10 if head[5] & 0x10 else 0)   # + footer
    return 0


def _parse_header(b, i):
    """(frame length, kbps, sample rate) for an MPEG-1 Layer III header at
    b[i], or None."""
    if i + 4 > len(b) or b[i] != 0xFF or (b[i + 1] & 0xFE) != 0xFA:
        return None                     # not sync + MPEG-1 + Layer III
    bi, si, pad = b[i + 2] >> 4, (b[i + 2] >> 2) & 3, (b[i + 2] >> 1) & 1
    if bi in (0, 15) or si == 3:
        return None                     # free format / bad index
    kbps, sr = KBPS[bi], SAMPLE_RATES[si]
    return 144000 * kbps // sr + pad, kbps, sr


def _first_frame(b, start):
    """Offset of the first valid frame at or after start, or -1."""
    end = min(len(b), start + SYNC_SEARCH)
    i = start
    while i < end:
        if _parse_header(b, i):
            return i
        i += 1
    return -1


def _vbr_header(b, i):
    """(kind, frame count or None) of the Xing/Info/VBRI header in the frame
    at b[i]; ("none", None) when it's a plain audio frame."""
    head = bytes(b[i:i + 200])
    for tag, kind in ((b"Xing", "xing"), (b"Info", "info")):
        j = head.find(tag)
        if j >= 0:
            flags = struct.unpack(">I", head[j + 4:j + 8])[0]
            frames = struct.unpack(">I", head[j + 8:j + 12])[0] if flags & 1 else None
            return kind, frames
    if head[36:40] == b"VBRI":
        return "vbri", struct.unpack(">I", head[50:54])[0]
    return "none", None


def _open_map(path):
    f = open(path, "rb")
    try:
        if os.fstat(f.fileno()).st_size == 0:
            return f, b""
        return f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
    except Exception:
        f.close()
        raise


def _scan(path):
    """(kind, header frame count, offset of the first audio frame, mmap, file)."""
    f, b = _open_map(path)
    i = _first_frame(b, audio_start(f))
    if i < 0:
        return "none", None, -1, b, f
    kind, frames = _vbr_header(b, i)
    if kind != "none":
        i += _parse_header(b, i)[0]     # skip the header frame itself
    return kind, frames, i, b, f


def _close(b, f):
    if isinstance(b, mmap.mmap):
        b.close()
    f.close()


def header_kind(path):
    """"xing" | "info" | "vbri" | "none", read from the first frame."""
    kind, _frames, _i, b, f = _scan(path)
    _close(b, f)
    return kind


def frame_stats(path, max_frames=None):
    """Walk the audio frames (not the Xing/Info/VBRI frame)."""
    _kind, _frames, i, b, f = _scan(path)
    frames, sr, rates = 0, 0, set()
    try:
        while i >= 0 and (max_frames is None or frames < max_frames):
            h = _parse_header(b, i)
            if not h:
                i = _first_frame(b, i + 1)      # garbage between frames: resync
                continue
            length, kbps, sr = h
            if i + length > len(b):
                break                           # truncated last frame
            frames += 1
            rates.add(kbps)
            i += length
    finally:
        _close(b, f)
    return FrameStats(frames, sr, rates)


def duration_seconds(path):
    """From the Xing/Info/VBRI frame count when there is one, else by
    walking the frames."""
    _kind, frames, i, b, f = _scan(path)
    try:
        h = _parse_header(b, i) if i >= 0 else None
        sr = h[2] if h else 0
    finally:
        _close(b, f)
    if not frames or not sr:
        st = frame_stats(path)
        frames, sr = st.frames, st.sample_rate
    return frames * SAMPLES_PER_FRAME / sr if sr else 0.0


def track_id(path):
    """Same id draai/library.py gives the file."""
    return hashlib.sha1(path.encode("utf-8", "surrogateescape")).hexdigest()[:16]


def find_candidates(folders, min_seconds=600):
    """Long VBR mp3s under the library folders, sorted by path."""
    out = []
    for folder in folders:
        for root, _dirs, names in os.walk(folder):
            for name in names:
                if not name.lower().endswith(".mp3"):
                    continue
                path = os.path.join(root, name)
                try:
                    kind = header_kind(path)
                    if kind == "info":
                        continue                        # already CBR
                    if kind == "none" and len(frame_stats(path, 3000).bitrates) <= 1:
                        continue                        # headerless CBR
                    seconds = duration_seconds(path)
                    if seconds < min_seconds:
                        continue
                    out.append(Candidate(path, folder, seconds,
                                         os.path.getsize(path), kind))
                except (OSError, ValueError):
                    continue
    return sorted(out, key=lambda c: c.path)


# ----------------------------------------------------------------------------
# a running DRAAI engine: never rewrite a set it is streaming right now
# ----------------------------------------------------------------------------

ENGINE_PORTS = range(8765, 8785)        # PREFERRED_PORT and its +19 fallbacks


def _get_json(url, timeout):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.load(r)


def busy_track_ids(ports=ENGINE_PORTS, timeout=1.0):
    """Track ids a DRAAI engine on this Mac is playing or has paused.
    Read-only: asks /api/state and /api/status, starts nothing."""
    busy = set()
    for port in ports:
        base = "http://127.0.0.1:%d" % port
        try:
            speakers = _get_json(base + "/api/state", timeout).get("speakers") or []
        except Exception:
            continue                            # no engine on this port
        for spk in speakers:
            try:
                st = _get_json("%s/api/status?speaker=%s" % (
                    base, urllib.parse.quote(spk.get("uuid", ""))), timeout)
            except Exception:
                continue
            if st.get("track_id") and st.get("state") != "STOPPED":
                busy.add(st["track_id"])
    return busy


# ----------------------------------------------------------------------------
# writing the converted set over the original, keeping the original safe
# ----------------------------------------------------------------------------

def backup_path(path, folder, backup_root):
    """Where the original goes: same place relative to its library folder."""
    return os.path.join(backup_root, os.path.relpath(path, folder))


def _copy_into(src, dst_handle):
    with open(src, "rb") as s:
        while True:
            chunk = s.read(1 << 20)
            if not chunk:
                break
            dst_handle.write(chunk)
    dst_handle.truncate()


def replace_in_place(path, new_path, folder, backup_root):
    """Copy the original to the backup folder, then write new_path's bytes
    INTO the existing file. Same inode, so its birth time (DRAAI's "added"
    date) stays; mtime is put back too. Returns the backup's path."""
    name = os.path.basename(path)
    backup = backup_path(path, folder, backup_root)
    if os.path.exists(backup):
        raise RuntimeError("A backup of \u201c%s\u201d already exists in %s, so it was "
                           "left alone." % (name, os.path.dirname(backup)))
    st = os.stat(path)
    try:
        os.makedirs(os.path.dirname(backup), exist_ok=True)
        shutil.copy2(path, backup)
    except OSError as e:
        try:
            os.remove(backup)               # our own half-written copy, not the original
        except OSError:
            pass
        raise RuntimeError("Couldn\u2019t make a backup of \u201c%s\u201d (%s), so it was "
                           "left alone." % (name, e.strerror or e))
    try:
        with open(path, "r+b") as f:
            _copy_into(new_path, f)
    except OSError as e:
        try:
            with open(path, "r+b") as f:     # put the original back
                _copy_into(backup, f)
            restored = "it was restored"
        except OSError:
            restored = "the original is safe at %s" % backup
        raise RuntimeError("Writing the converted \u201c%s\u201d failed (%s); %s."
                           % (name, e.strerror or e, restored))
    finally:
        os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))
    return backup
