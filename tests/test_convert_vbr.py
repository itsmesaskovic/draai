#!/usr/bin/env python3
"""Tests for tools/convert_vbr_sets.py (VBR sets -> 320 kbps CBR, in place).

Run from the repository root:   python3 tests/test_convert_vbr.py

No ffmpeg, no network, no speakers: mp3 files are hand-built from frame
headers, and ffmpeg/engine calls are faked.
"""
import contextlib
import hashlib
import http.server
import importlib.util
import io
import json
import os
import shutil
import struct
import sys
import tempfile
import threading
import types
import unittest
import unittest.mock
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, ROOT)

_spec = importlib.util.spec_from_file_location(
    "cvs", os.path.join(ROOT, "tools", "convert_vbr_sets.py"))
cvs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cvs)

KBPS = [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320]
SR_INDEX = {44100: 0, 48000: 1, 32000: 2}


def frame(kbps, sample_rate=48000, body=b""):
    """One MPEG-1 Layer III frame (no CRC, no padding), zero-filled."""
    hdr = bytes([0xFF, 0xFB, (KBPS.index(kbps) << 4) | (SR_INDEX[sample_rate] << 2), 0xC4])
    length = 144000 * kbps // sample_rate
    data = hdr + body
    return data + b"\0" * (length - len(data))


def make_mp3(path, bitrates_kbps, tag=b"Xing", id3=True, sample_rate=48000):
    """Write a fake mp3: optional ID3v2 header, optional Xing/Info/VBRI
    header frame (frame count = number of audio frames), then one audio
    frame per bitrate."""
    out = b""
    if id3:
        out += b"ID3\x03\x00\x00\x00\x00\x00\x00"
    if tag is not None:
        if tag == b"VBRI":
            body = b"\0" * 32 + b"VBRI" + b"\0" * 6 + struct.pack(">II", 0, len(bitrates_kbps))
        else:
            body = b"\0" * 32 + tag + struct.pack(">II", 1, len(bitrates_kbps))
        out += frame(128, sample_rate, body)
    for k in bitrates_kbps:
        out += frame(k, sample_rate)
    with open(path, "wb") as f:
        f.write(out)
    return path


def library_id(path):
    """The track id draai/library.py gives a file."""
    return hashlib.sha1(path.encode("utf-8", "surrogateescape")).hexdigest()[:16]


class Tmp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def p(self, *parts):
        path = os.path.join(self.tmp, *parts)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        return path


class HeadersAndCandidates(Tmp):
    def test_header_kinds(self):
        for tag, kind in ((b"Xing", "xing"), (b"Info", "info"),
                          (b"VBRI", "vbri"), (None, "none")):
            path = make_mp3(self.p("%s.mp3" % kind), [128] * 5, tag=tag)
            self.assertEqual(cvs.header_kind(path), kind)

    def test_frame_stats_counts_frames_and_bitrates(self):
        path = make_mp3(self.p("a.mp3"), [128, 320, 192] * 10)
        st = cvs.frame_stats(path)
        self.assertEqual(st.frames, 30)
        self.assertEqual(st.bitrates, {128, 192, 320})
        self.assertEqual(st.sample_rate, 48000)

    def test_duration_from_xing_frames(self):
        path = make_mp3(self.p("a.mp3"), [128] * 1000)
        self.assertAlmostEqual(cvs.duration_seconds(path), 24.0, places=3)

    def test_find_candidates_picks_long_vbr_only(self):
        lib = os.path.dirname(self.p("lib", "x"))
        long_n = 500                                   # 500 frames = 12 s at 48 kHz
        want = {
            make_mp3(self.p("lib", "long-xing.mp3"), [128, 192] * (long_n // 2)),
            make_mp3(self.p("lib", "sub", "headerless-vbr.mp3"), [128, 256] * (long_n // 2), tag=None),
        }
        make_mp3(self.p("lib", "long-info.mp3"), [320] * long_n, tag=b"Info")
        make_mp3(self.p("lib", "short-xing.mp3"), [128, 192] * 100)          # ~5 s
        make_mp3(self.p("lib", "headerless-cbr.mp3"), [320] * long_n, tag=None)
        with open(self.p("lib", "set.flac"), "wb") as f:
            f.write(b"fLaC" + b"\0" * 100)
        found = cvs.find_candidates([lib], min_seconds=10)
        self.assertEqual({c.path for c in found}, want)
        for c in found:
            self.assertEqual(c.folder, lib)
            self.assertGreaterEqual(c.seconds, 10)
            self.assertEqual(c.size, os.path.getsize(c.path))
        self.assertEqual([c.path for c in found], sorted(c.path for c in found))

    def test_info_header_is_not_a_candidate(self):
        lib = os.path.dirname(self.p("lib", "a.mp3"))
        path = make_mp3(self.p("lib", "a.mp3"), [128, 192] * 300)
        self.assertEqual(len(cvs.find_candidates([lib], min_seconds=10)), 1)
        make_mp3(path, [320] * 600, tag=b"Info")          # what --apply leaves behind
        self.assertEqual(cvs.find_candidates([lib], min_seconds=10), [])

    def test_track_id_matches_library_for_unicode_path(self):
        path = self.p("𝗟𝗮𝗱𝘆 𝗧𝗲𝘀𝘀 🔥.mp3")
        self.assertEqual(cvs.track_id(path), library_id(path))


class FakeEngine(http.server.BaseHTTPRequestHandler):
    """Answers the two read-only engine endpoints the tool asks."""
    STATUS = {"A": {"state": "PLAYING", "track_id": "abc"},
              "B": {"state": "STOPPED", "track_id": "def"}}

    def log_message(self, *a):
        pass

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        if u.path == "/api/state":
            body = {"speakers": [{"uuid": "A"}, {"uuid": "B"}]}
        elif u.path == "/api/status":
            body = self.STATUS[urllib.parse.parse_qs(u.query)["speaker"][0]]
        else:
            self.send_response(404); self.end_headers(); return
        data = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class EngineCheck(unittest.TestCase):
    def test_busy_track_ids_from_engine(self):
        httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeEngine)
        port = httpd.server_address[1]
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            self.assertEqual(cvs.busy_track_ids(ports=[port]), {"abc"})
        finally:
            httpd.shutdown()
            httpd.server_close()
        self.assertEqual(cvs.busy_track_ids(ports=[port], timeout=0.5), set())   # nothing there now


class InPlace(Tmp):
    def _pair(self, name="Set.mp3", sub=""):
        folder = os.path.dirname(self.p("lib", "x"))
        path = self.p("lib", sub, name) if sub else self.p("lib", name)
        with open(path, "wb") as f:
            f.write(b"OLD" * 1000)
        os.utime(path, (1_600_000_000, 1_600_000_000))
        new = self.p("tmp", "new.mp3")
        with open(new, "wb") as f:
            f.write(b"NEW" * 1500)
        return folder, path, new, os.path.join(self.tmp, "backup")

    def test_replace_keeps_inode_and_mtime(self):
        folder, path, new, backup_root = self._pair()
        ino = os.stat(path).st_ino
        backup = cvs.replace_in_place(path, new, folder, backup_root)
        st = os.stat(path)
        self.assertEqual(st.st_ino, ino)
        self.assertAlmostEqual(st.st_mtime, 1_600_000_000, delta=1)
        with open(path, "rb") as f:
            self.assertEqual(f.read(), b"NEW" * 1500)
        with open(backup, "rb") as f:
            self.assertEqual(f.read(), b"OLD" * 1000)

    def test_backup_keeps_relative_path_with_unicode(self):
        folder, path, new, backup_root = self._pair("𝗧𝗲𝘀𝘀 🔥.mp3", sub="Sub")
        backup = cvs.replace_in_place(path, new, folder, backup_root)
        self.assertEqual(backup, os.path.join(backup_root, "Sub", "𝗧𝗲𝘀𝘀 🔥.mp3"))
        self.assertEqual(cvs.backup_path(path, folder, backup_root), backup)
        self.assertTrue(os.path.isfile(backup))

    def test_existing_backup_is_never_overwritten(self):
        folder, path, new, backup_root = self._pair()
        backup = cvs.backup_path(path, folder, backup_root)
        os.makedirs(os.path.dirname(backup), exist_ok=True)
        with open(backup, "wb") as f:
            f.write(b"EARLIER")
        with self.assertRaises(RuntimeError):
            cvs.replace_in_place(path, new, folder, backup_root)
        with open(path, "rb") as f:
            self.assertEqual(f.read(), b"OLD" * 1000)
        with open(backup, "rb") as f:
            self.assertEqual(f.read(), b"EARLIER")

    def test_replace_fails_cleanly_when_backup_fails(self):
        folder, path, new, backup_root = self._pair()

        def full_disk(*a, **kw):
            raise OSError(28, "No space left on device")

        with unittest.mock.patch.object(cvs.shutil, "copy2", full_disk):
            with self.assertRaises(RuntimeError) as cm:
                cvs.replace_in_place(path, new, folder, backup_root)
        self.assertNotIn("Traceback", str(cm.exception))
        self.assertIn("backup", str(cm.exception).lower())
        with open(path, "rb") as f:
            self.assertEqual(f.read(), b"OLD" * 1000)

    def test_original_restored_when_writing_fails(self):
        folder, path, new, backup_root = self._pair()
        real = cvs._copy_into
        calls = []

        def flaky(src, handle):
            calls.append(src)
            if len(calls) == 1:             # writing the new content: disk full halfway
                handle.write(b"HALF")
                raise OSError(28, "No space left on device")
            return real(src, handle)

        with unittest.mock.patch.object(cvs, "_copy_into", flaky):
            with self.assertRaises(RuntimeError) as cm:
                cvs.replace_in_place(path, new, folder, backup_root)
        self.assertIn("restored", str(cm.exception))
        with open(path, "rb") as f:
            self.assertEqual(f.read(), b"OLD" * 1000)


def pcm_for_envelope(env, win=240):
    """int16 PCM whose max-abs envelope per `win` samples is exactly env."""
    out = bytearray()
    for v in env:
        out += struct.pack("<h", v) + b"\0\0" * (win - 1)
    return bytes(out)


class EncodeAndVerify(Tmp):
    def test_cbr_argv_is_320k_cbr_with_tags_and_cover(self):
        argv = cvs.cbr_argv("/bin/ffmpeg", "in.mp3", "out.mp3")
        self.assertEqual(argv[0], "/bin/ffmpeg")
        self.assertEqual(argv[-1], "out.mp3")
        for pair in (["-i", "in.mp3"], ["-b:a", "320k"], ["-c:a", "libmp3lame"],
                     ["-map", "0:v?"], ["-c:v", "copy"], ["-map_metadata", "0"],
                     ["-write_xing", "1"], ["-f", "mp3"]):
            self.assertTrue(any(argv[i:i + 2] == pair for i in range(len(argv))), pair)

    def _src_dst(self, dst_tag=b"Info", dst_frames=1000):
        src = make_mp3(self.p("src.mp3"), [128, 192] * 500)
        dst = make_mp3(self.p("dst.mp3"), [320] * dst_frames, tag=dst_tag)
        return src, dst

    def test_verify_passes_matching_info_file(self):
        self.assertEqual(cvs.verify(*self._src_dst()), [])

    def test_verify_flags_missing_info_header(self):
        problems = cvs.verify(*self._src_dst(dst_tag=b"Xing"))
        self.assertEqual(len(problems), 1)
        self.assertIn("constant bitrate", problems[0])

    def test_verify_flags_duration_change(self):
        problems = cvs.verify(*self._src_dst(dst_frames=900))
        self.assertEqual(len(problems), 1)
        self.assertIn("length", problems[0])

    def test_verify_flags_lost_tags(self):
        src, dst = self._src_dst()
        tags = {src: {"title": "Set", "source_url": "https://example.com/v"},
                dst: {"title": "Set"}}
        with unittest.mock.patch.object(cvs, "read_tags", lambda p, *a: tags[p]):
            problems = cvs.verify(src, dst)
        self.assertEqual(len(problems), 1)
        self.assertIn("source link", problems[0])

    def test_alignment_offset_finds_zero(self):
        amp = [1 + (i * 7919) % 997 for i in range(5000)]       # deterministic, non-periodic
        k0 = round(60 / 0.03)
        for shift in (0, 3):
            pcm = pcm_for_envelope(amp[k0 + shift:k0 + shift + 666])
            fake = lambda *a, **kw: types.SimpleNamespace(returncode=0, stdout=pcm, stderr=b"")
            with unittest.mock.patch.object(cvs.subprocess, "run", fake):
                self.assertEqual(cvs.alignment_offset("ffmpeg", "x.mp3", amp, 60), shift)

    def test_alignment_offset_none_when_nothing_matches(self):
        amp = [1 + (i * 7919) % 997 for i in range(5000)]
        pcm = pcm_for_envelope([1000 if i % 2 else 1 for i in range(666)])
        fake = lambda *a, **kw: types.SimpleNamespace(returncode=0, stdout=pcm, stderr=b"")
        with unittest.mock.patch.object(cvs.subprocess, "run", fake):
            self.assertIsNone(cvs.alignment_offset("ffmpeg", "x.mp3", amp, 60))


class Cli(Tmp):
    def setUp(self):
        super().setUp()
        self.lib = os.path.dirname(self.p("lib", "x"))
        self.one = make_mp3(self.p("lib", "One set.mp3"), [128, 192] * 300)       # 14.4 s
        self.two = make_mp3(self.p("lib", "Sub", "Two set.mp3"), [128, 256] * 300)
        cfg = self.p("config.json")
        with open(cfg, "w") as f:
            json.dump({"folders": [self.lib]}, f)
        self.backup = os.path.join(self.tmp, "backup")
        self.patches = [unittest.mock.patch.object(cvs, "CONFIG_PATH", cfg),
                        unittest.mock.patch.object(cvs, "ANALYSIS_DIR", os.path.join(self.tmp, "analysis"))]
        for pt in self.patches:
            pt.start()

    def tearDown(self):
        for pt in self.patches:
            pt.stop()
        super().tearDown()

    def run_main(self, *args):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            code = cvs.main(["--min-minutes", "0.1", "--backup", self.backup] + list(args))
        return code, buf.getvalue()

    def snapshot(self):
        out = {}
        for p in (self.one, self.two):
            with open(p, "rb") as f:
                out[p] = f.read()
        return out

    def test_dry_run_changes_nothing(self):
        before = self.snapshot()
        with unittest.mock.patch.object(cvs, "busy_track_ids", lambda *a, **k: self.fail("dry run asked the engine")):
            code, out = self.run_main()
        self.assertEqual(code, 0)
        self.assertEqual(self.snapshot(), before)
        self.assertIn("One set.mp3", out)
        self.assertIn("Two set.mp3", out)
        self.assertIn("--apply", out)
        self.assertFalse(os.path.exists(self.backup))

    def test_apply_skips_busy_and_reports(self):
        def fake_encode(argv, **kw):
            if "-write_xing" in argv:              # the encode: an Info file, same frame count
                make_mp3(argv[-1], [320] * cvs.frame_stats(argv[argv.index("-i") + 1]).frames,
                         tag=b"Info")
            return types.SimpleNamespace(returncode=0, stdout="", stderr="")

        before = self.snapshot()
        with unittest.mock.patch.object(cvs, "find_tool", lambda n: "/usr/bin/ffmpeg"), \
                unittest.mock.patch.object(cvs, "busy_track_ids", lambda *a, **k: {cvs.track_id(self.one)}), \
                unittest.mock.patch.object(cvs.subprocess, "run", fake_encode):
            code, out = self.run_main("--apply")
        self.assertEqual(code, 0, out)
        with open(self.one, "rb") as f:
            self.assertEqual(f.read(), before[self.one])            # playing: untouched
        self.assertIn("skipped", out)
        self.assertEqual(cvs.header_kind(self.two), "info")          # converted in place
        with open(os.path.join(self.backup, "Sub", "Two set.mp3"), "rb") as f:
            self.assertEqual(f.read(), before[self.two])
        leftovers = [n for _r, _d, ns in os.walk(self.tmp) for n in ns if "cbr-tmp" in n]
        self.assertEqual(leftovers, [])

    def test_apply_reports_a_failed_encode_and_keeps_the_original(self):
        before = self.snapshot()
        fail = lambda argv, **kw: types.SimpleNamespace(returncode=1, stdout="", stderr="Encoder exploded\n")
        with unittest.mock.patch.object(cvs, "find_tool", lambda n: "/usr/bin/ffmpeg"), \
                unittest.mock.patch.object(cvs, "busy_track_ids", lambda *a, **k: set()), \
                unittest.mock.patch.object(cvs.subprocess, "run", fail):
            code, out = self.run_main("--apply")
        self.assertEqual(code, 1)
        self.assertEqual(self.snapshot(), before)
        self.assertIn("Encoder exploded", out)
        self.assertNotIn("Traceback", out)

    def test_apply_without_ffmpeg_is_a_sentence(self):
        with unittest.mock.patch.object(cvs, "find_tool", lambda n: None):
            code, out = self.run_main("--apply")
        self.assertEqual(code, 1)
        self.assertIn("ffmpeg", out)
        self.assertNotIn("Traceback", out)


if __name__ == "__main__":
    unittest.main(verbosity=1)
