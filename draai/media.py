"""Media URL helpers + external-tool discovery (ffmpeg / yt-dlp)."""
import os
import shutil
import socket
import subprocess
import urllib.parse

from draai import state


def local_ip_facing(speaker_ip):
    """The IP of the interface this Mac uses to reach the speaker."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect((speaker_ip, 1400))
        return s.getsockname()[0]
    finally:
        s.close()


def media_url(track, speaker_ip):
    host = local_ip_facing(speaker_ip)
    name = urllib.parse.quote(track["title"] + track["ext"])
    return "http://%s:%d/media/%s/%s" % (host, state.server_port, track["id"], name)


def find_tool(name):
    p = shutil.which(name)
    if p:
        return p
    for d in ("/opt/homebrew/bin", "/usr/local/bin"):
        c = os.path.join(d, name)
        if os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    return None


PROBE_TIMEOUT = 10          # seconds for one ffprobe run


def probe_duration(path):
    """A file's length in seconds via ffprobe; 0.0 when ffprobe is missing or fails."""
    ffprobe = find_tool("ffprobe")
    if not ffprobe or not path:
        return 0.0
    try:
        r = subprocess.run([ffprobe, "-v", "error", "-show_entries", "format=duration",
                            "-of", "default=nw=1:nk=1", path],
                           stdin=subprocess.DEVNULL, capture_output=True, text=True,
                           timeout=PROBE_TIMEOUT)
        d = float(r.stdout.strip().splitlines()[0])
        return d if d > 0 else 0.0
    except Exception:
        return 0.0
