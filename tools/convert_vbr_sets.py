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
import subprocess
import sys
import urllib.parse
import urllib.request

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from draai.constants import CONFIG_PATH, RESUME_MIN_TRACK   # noqa: E402
from draai.library import _scan_root, _tags_mp3             # noqa: E402
from draai.media import find_tool                           # noqa: E402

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
    """Long VBR mp3s among the files DRAAI's own library scan lists (so
    hidden files and folders are skipped exactly as DRAAI skips them),
    sorted by path."""
    out = []
    for folder in folders:
        for t in _scan_root(folder, len(folders) > 1):
            path = t["path"]
            if t.get("ext") != ".mp3":
                continue
            try:
                kind = header_kind(path)
                if kind == "info":
                    continue                        # already CBR
                if kind == "none" and len(frame_stats(path, 3000).bitrates) <= 1:
                    continue                        # headerless CBR
                seconds = duration_seconds(path)
                if seconds < min_seconds:
                    continue
                out.append(Candidate(path, folder, seconds, os.path.getsize(path), kind))
            except Exception:
                continue                            # unreadable/malformed: leave it be
    return sorted(out, key=lambda c: c.path)


# ----------------------------------------------------------------------------
# a running DRAAI engine: never rewrite a set it is streaming right now
# ----------------------------------------------------------------------------

ENGINE_PORTS = range(8765, 8785)        # PREFERRED_PORT and its +19 fallbacks


def _get_json(url, timeout):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.load(r)


class EngineUnsure(RuntimeError):
    """A DRAAI engine is running but couldn't say what a speaker plays."""


def busy_track_ids(ports=ENGINE_PORTS, timeout=10.0):
    """Track ids a DRAAI engine on this Mac is playing or has paused.
    Read-only: asks /api/state and /api/status, starts nothing. Raises
    EngineUnsure when an engine answers but a speaker's status doesn't come
    (the engine's own speaker calls may take up to 8 s)."""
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
                raise EngineUnsure("DRAAI didn\u2019t say what \u201c%s\u201d is playing"
                                   % (spk.get("name") or spk.get("uuid") or "a speaker"))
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


MARKER_SUFFIX = ".pending"     # next to a backup while its original is being rewritten


def _same_bytes(a, b):
    import filecmp
    return filecmp.cmp(a, b, shallow=False)


def _flush_to_disk(path):
    """Make sure the file's bytes are on the disk itself, not in a cache."""
    import fcntl
    with open(path, "rb") as f:
        if hasattr(fcntl, "F_FULLFSYNC"):
            fcntl.fcntl(f.fileno(), fcntl.F_FULLFSYNC)
        else:
            os.fsync(f.fileno())


def _write_marker(backup, path):
    with open(backup + MARKER_SUFFIX, "w") as f:
        json.dump({"path": path}, f)
        f.flush()
        os.fsync(f.fileno())


def pending_markers(backup_root):
    """Originals whose rewrite started but never finished (sorted)."""
    out = []
    for root, _dirs, names in os.walk(backup_root):
        for name in names:
            if name.endswith(MARKER_SUFFIX):
                try:
                    with open(os.path.join(root, name)) as f:
                        out.append(json.load(f)["path"])
                except (OSError, ValueError, KeyError):
                    continue
    return sorted(out)


def _restore(backup, path):
    """Write the backup's bytes back into the original file; True if they match."""
    bst = os.stat(backup)
    with open(path, "r+b" if os.path.exists(path) else "wb") as f:
        _copy_into(backup, f)
    os.utime(path, ns=(bst.st_atime_ns, bst.st_mtime_ns))
    return _same_bytes(backup, path)


def recover_interrupted(backup_root):
    """Put back every original whose rewrite was cut off (power loss, a
    killed run). Returns [(path, None or the reason it couldn't)]."""
    results = []
    for root, _dirs, names in os.walk(backup_root):
        for name in sorted(names):
            if not name.endswith(MARKER_SUFFIX):
                continue
            marker = os.path.join(root, name)
            backup = marker[:-len(MARKER_SUFFIX)]
            try:
                with open(marker) as f:
                    path = json.load(f)["path"]
            except (OSError, ValueError, KeyError):
                continue
            try:
                if not os.path.isfile(backup):
                    raise OSError("its backup is missing")
                if not _restore(backup, path):
                    raise OSError("the restored copy didn\u2019t match its backup")
                os.remove(marker)
                results.append((path, None))
            except OSError as e:
                results.append((path, "couldn\u2019t restore it (%s); the original is at %s"
                                % (getattr(e, "strerror", None) or e, backup)))
    return sorted(results)


def replace_in_place(path, new_path, folder, backup_root):
    """Copy the original to the backup folder, then write new_path's bytes
    INTO the existing file. Same inode, so its birth time (DRAAI's "added"
    date) stays; mtime is put back too. A marker next to the backup lives
    for exactly the duration of the rewrite, so a run cut off by a crash or
    power loss is repaired by recover_interrupted. Returns the backup's path."""
    name = os.path.basename(path)
    backup = backup_path(path, folder, backup_root)
    if os.path.exists(backup):
        if not _same_bytes(backup, path):
            raise RuntimeError("A different backup of \u201c%s\u201d already exists in %s, "
                               "so it was left alone." % (name, os.path.dirname(backup)))
    else:
        try:
            os.makedirs(os.path.dirname(backup), exist_ok=True)
            shutil.copy2(path, backup)
        except OSError as e:
            try:
                os.remove(backup)           # our own half-written copy, not the original
            except OSError:
                pass
            raise RuntimeError("Couldn\u2019t make a backup of \u201c%s\u201d (%s), so it "
                               "was left alone." % (name, e.strerror or e))
    _flush_to_disk(backup)
    st = os.stat(path)
    _write_marker(backup, path)
    try:
        with open(path, "r+b") as f:
            _copy_into(new_path, f)
        if not _same_bytes(path, new_path):
            raise OSError("the written file didn\u2019t match the converted one")
    except BaseException as e:              # incl. Ctrl-C: never leave a half-written set
        try:
            restored = _restore(backup, path)
        except BaseException:
            restored = False
        if restored:
            os.remove(backup + MARKER_SUFFIX)
        os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))
        if not isinstance(e, OSError):
            raise
        raise RuntimeError("Writing the converted \u201c%s\u201d failed (%s); %s."
                           % (name, e.strerror or e,
                              "it was restored" if restored else
                              "the original is safe at %s and will be put back on the "
                              "next --apply run" % backup))
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))
    os.remove(backup + MARKER_SUFFIX)
    return backup


# ----------------------------------------------------------------------------
# encoding and checking the result before anything is replaced
# ----------------------------------------------------------------------------

TAG_KEYS = ("title", "artist", "album", "has_art", "source_url")
TAG_WORDS = {"title": "title", "artist": "artist", "album": "album",
             "has_art": "cover art", "source_url": "source link"}
DURATION_SLACK = 0.05          # LAME padding can add a frame (24-26 ms)
ENV_SR, ENV_STEP = 8000, 0.03   # the analysis cache's envelope: draai/analysis.py
ALIGN_SEARCH = 33               # +-1 s of 30 ms frames
ALIGN_MIN_R = 0.9             # same audio: real matches score ~1.0


def cbr_argv(ffmpeg, src, dst):
    """320 kbps CBR with an Info header; tags, cover art and source link kept."""
    return [ffmpeg, "-v", "error", "-y", "-i", src,
            "-map", "0:a", "-map", "0:v?",
            "-c:a", "libmp3lame", "-b:a", "320k", "-c:v", "copy",
            "-map_metadata", "0", "-id3v2_version", "3", "-write_xing", "1",
            "-f", "mp3", dst]                   # dst isn't named .mp3 (see main)


def _pearson(x, y):
    n = len(x)
    mx, my = sum(x) / n, sum(y) / n
    num = sxx = syy = 0.0
    for a, b in zip(x, y):
        da, db = a - mx, b - my
        num += da * db
        sxx += da * da
        syy += db * db
    return num / (sxx * syy) ** 0.5 if sxx and syy else 0.0


def _envelope(ffmpeg, path, start, seconds, step=ENV_STEP):
    """Max-abs envelope of an exact decode (-ss after -i) from start."""
    import array
    r = subprocess.run([ffmpeg, "-v", "error", "-i", path, "-ss", "%.3f" % max(0.0, start),
                        "-t", "%.3f" % seconds, "-vn", "-ac", "1", "-ar", str(ENV_SR),
                        "-f", "s16le", "-"], capture_output=True)
    a = array.array("h")
    a.frombytes(r.stdout[:len(r.stdout) // 2 * 2])
    if sys.byteorder == "big":
        a.byteswap()
    win = int(ENV_SR * step)
    return [max(max(a[i:i + win]), -min(a[i:i + win]), 1)
            for i in range(0, len(a) - win + 1, win)]


def alignment_offset(ffmpeg, dst, src, t, step=ENV_STEP):
    """Frames by which the converted file's audio at t is shifted against the
    original's (0 = aligned; None if nothing matches). The original, not the
    analysis cache, is the reference: the cache is a full decode of the
    original, so lining up with it is the same thing, and the same audio
    correlates strongly even where the cached envelope alone is ambiguous."""
    t = max(t, ALIGN_SEARCH * step)
    ref = _envelope(ffmpeg, src, t - ALIGN_SEARCH * step, 20 + 2 * ALIGN_SEARCH * step, step)
    env = _envelope(ffmpeg, dst, t, 20, step)
    if len(env) < 100:
        return None
    best_r, best_d = -2.0, None
    for d in range(-ALIGN_SEARCH, ALIGN_SEARCH + 1):
        seg = ref[ALIGN_SEARCH + d:ALIGN_SEARCH + d + len(env)]
        if len(seg) < len(env):
            continue
        rr = _pearson(seg, env)
        if rr > best_r:
            best_r, best_d = rr, d
    return best_d if best_r >= ALIGN_MIN_R else None


def _tags(path):
    """DRAAI's own mp3 tag reader, whatever the file is called (the converted
    file has a temp name, and read_tags picks its parser by extension)."""
    try:
        return _tags_mp3(path, False)
    except Exception:
        return {}


def verify(src, dst, ffmpeg=None):
    """Problems with the converted file, as sentences; [] means safe to use."""
    problems = []
    if header_kind(dst) != "info":
        problems.append("The converted file isn\u2019t constant bitrate.")
    d_src, d_dst = duration_seconds(src), duration_seconds(dst)
    if abs(d_dst - d_src) > DURATION_SLACK:
        problems.append("The converted file\u2019s length changed (%.2f s \u2192 %.2f s)."
                        % (d_src, d_dst))
    t_src, t_dst = _tags(src), _tags(dst)
    lost = [TAG_WORDS[k] for k in TAG_KEYS if t_src.get(k) != t_dst.get(k)]
    if lost:
        problems.append("The converted file lost or changed its %s." % ", ".join(lost))
    if ffmpeg and not problems:
        for frac in (0.2, 0.5, 0.8):
            off = alignment_offset(ffmpeg, dst, src, d_src * frac)
            if off != 0:
                problems.append("The converted audio doesn\u2019t line up with the "
                                "waveform at %d:%02d." % divmod(int(d_src * frac), 60))
                break
    return problems


# ----------------------------------------------------------------------------
# command line
# ----------------------------------------------------------------------------

DEFAULT_BACKUP = os.path.expanduser("~/DRAAI-VBR-originals")
CBR_BYTES_PER_SEC = 320000 // 8
TMP_SUFFIX = ".cbr-tmp"      # not ".mp3": a library rescan mustn't pick it up


def _clock(seconds):
    s = int(round(seconds))
    return "%d:%02d:%02d" % (s // 3600, s // 60 % 60, s % 60) if s >= 3600 \
        else "%d:%02d" % (s // 60, s % 60)


def _library_folders():
    try:
        with open(CONFIG_PATH) as f:
            folders = json.load(f).get("folders") or []
    except (OSError, ValueError):
        folders = []
    return [f for f in folders if os.path.isdir(f)] or [os.path.expanduser("~/Music")]


def _busy_reason(c):
    """None when DRAAI isn't playing this set, else why it's skipped."""
    try:
        busy = busy_track_ids()
    except EngineUnsure as e:
        return ("couldn\u2019t tell whether DRAAI is playing it (%s). Stop playback or "
                "quit DRAAI and run again" % e)
    return "it is playing in DRAAI right now" if track_id(c.path) in busy else None


def _convert_one(ffmpeg, c, backup_root):
    """("converted" | "skipped" | "failed", reason or None)."""
    tmp = c.path + TMP_SUFFIX
    try:
        why = _busy_reason(c)
        if why:
            return "skipped", why
        r = subprocess.run(cbr_argv(ffmpeg, c.path, tmp), capture_output=True, text=True)
        if r.returncode != 0 or not os.path.isfile(tmp):
            lines = [l for l in (r.stderr or "").strip().splitlines() if l.strip()]
            return "failed", "ffmpeg couldn\u2019t convert it" + (": " + lines[-1] if lines else ".")
        problems = verify(c.path, tmp, ffmpeg)
        if problems:
            return "failed", " ".join(problems)
        why = _busy_reason(c)               # encoding can take minutes: ask again
        if why:
            return "skipped", why
        replace_in_place(c.path, tmp, c.folder, backup_root)
        return "converted", None
    except RuntimeError as e:
        return "failed", str(e)
    except Exception as e:
        return "failed", "It couldn\u2019t be converted (%s)." % (getattr(e, "strerror", None) or e)
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(
        description="Convert long VBR mp3 sets in your DRAAI library to 320 kbps "
                    "CBR, so seeking lands where the clock says.")
    ap.add_argument("--apply", action="store_true", help="convert (default: only list)")
    ap.add_argument("--backup", default=DEFAULT_BACKUP,
                    help="where the originals go (default: %(default)s)")
    ap.add_argument("--min-minutes", type=float, default=RESUME_MIN_TRACK / 60,
                    help="only sets at least this long (default: %(default)g)")
    args = ap.parse_args(argv)

    pending = pending_markers(args.backup)
    if pending and not args.apply:
        print("%d set(s) were interrupted during an earlier run and are not playable "
              "as they are:" % len(pending))
        for p in pending:
            print("  " + p)
        print("Run with --apply to restore them from %s first.\n" % args.backup)
    elif pending:
        for path, why in recover_interrupted(args.backup):
            print(("Restored \u201c%s\u201d from its backup (an earlier run was interrupted)."
                   % os.path.basename(path)) if not why else
                  ("Couldn\u2019t restore \u201c%s\u201d: %s." % (os.path.basename(path), why)))

    folders = _library_folders()
    found = find_candidates(folders, args.min_minutes * 60)
    if not found:
        print("No VBR sets of %g minutes or longer in %s. Nothing to do."
              % (args.min_minutes, ", ".join(folders)))
        return 0

    if not args.apply:
        now = sum(c.size for c in found)
        after = sum(c.seconds * CBR_BYTES_PER_SEC for c in found)
        for c in found:
            print("  %8s  %6.0f MB \u2192 %4.0f MB  %s" % (
                _clock(c.seconds), c.size / 1e6, c.seconds * CBR_BYTES_PER_SEC / 1e6,
                os.path.relpath(c.path, c.folder)))
        print("\n%d VBR sets, %.1f GB now, about %.1f GB as 320 kbps CBR."
              % (len(found), now / 1e9, after / 1e9))
        print("Run again with --apply to convert them. The originals will be copied "
              "to %s first." % args.backup)
        return 0

    ffmpeg = find_tool("ffmpeg")
    if not ffmpeg:
        print("Converting needs ffmpeg. In Terminal run:  brew install ffmpeg")
        return 1

    converted, skipped, failed = [], [], []
    for n, c in enumerate(found, 1):
        name = os.path.relpath(c.path, c.folder)
        print("[%d/%d] %s \u2026 " % (n, len(found), name), end="", flush=True)
        status, reason = _convert_one(ffmpeg, c, args.backup)
        if status == "converted":
            converted.append(name)
            print("done", flush=True)
        elif status == "skipped":
            skipped.append((name, reason))
            print("skipped: " + reason, flush=True)
        else:
            failed.append((name, reason))
            print("not converted: " + reason, flush=True)

    print("\nConverted %d, skipped %d, not converted %d."
          % (len(converted), len(skipped), len(failed)))
    for name, why in skipped:
        print("  skipped: %s (%s)" % (name, why))
    for name, why in failed:
        print("  not converted: %s \u2014 %s" % (name, why))
    if converted:
        print("Originals are in %s. Delete that folder once you\u2019re happy." % args.backup)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
