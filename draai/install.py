"""How DRAAI is installed, and starting it at login.

Leaf module (stdlib + constants only). A Homebrew install lives under
<prefix>/Cellar/draai/<version>/; there brew owns autostart
(`brew services`) and updates (`brew upgrade`), so we hand off to it
instead of writing our own LaunchAgent.
"""
import json
import os
import re
import signal
import subprocess
import sys
import time
import urllib.request

from draai.constants import PREFERRED_PORT

_PKG_FILE = os.path.abspath(__file__)


def install_kind(path=None):
    """'homebrew', 'pyz' (a downloaded draai.pyz) or 'source' (python -m draai)."""
    p = os.path.realpath(path or _PKG_FILE).replace(os.sep, "/")
    if "/Cellar/draai/" in p:
        return "homebrew"
    if ".pyz/" in p:
        return "pyz"
    return "source"


def engine_info(ports=None, timeout=0.5):
    """The first DRAAI engine running on this Mac as {"url", "port", "version",
    "install"}, or None. Only counts a server whose /api/state looks like DRAAI's."""
    for port in ports or range(PREFERRED_PORT, PREFERRED_PORT + 20):
        try:
            with urllib.request.urlopen(
                    "http://127.0.0.1:%d/api/state" % port, timeout=timeout) as r:
                d = json.load(r)
        except Exception:
            continue
        if isinstance(d, dict) and "version" in d and "speakers" in d:
            return {"url": "http://localhost:%d" % port, "port": port,
                    "version": str(d.get("version") or ""), "install": d.get("install")}
    return None


def running_engine(ports=None, timeout=0.5):
    """URL of a DRAAI engine already running on this Mac, or None."""
    e = engine_info(ports, timeout)
    return e["url"] if e else None


def is_older(version, than):
    """True when version string `version` comes before `than` (2.9.1 < 2.9.2)."""
    def key(v):
        return tuple(int(x) if x.isdigit() else 0 for x in re.split(r"[.+-]", v or ""))
    return key(version) < key(than)


def listening_pids(port):
    """PIDs listening on a TCP port, via lsof (always on macOS). [] when unknown."""
    try:
        r = subprocess.run(["lsof", "-nP", "-t", "-iTCP:%d" % port, "-sTCP:LISTEN"],
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=5)
        return [int(x) for x in r.stdout.split() if x.isdigit()]
    except Exception:
        return []


def replace_engine(old, version, wait=12.0, ports=None, sleep=time.sleep, clock=time.monotonic):
    """Stop an older running engine so `version` takes over.

    Returns ("replaced", url) when a current engine answers afterwards (brew
    services' keep_alive restarts the service on the upgraded files),
    ("free", None) when this process should start the engine itself, or
    ("stuck", url) when the old engine would not stop."""
    for pid in listening_pids(old["port"]):
        if pid != os.getpid():
            try:
                os.kill(pid, signal.SIGTERM)      # the engine exits cleanly on SIGTERM
            except OSError:
                pass
    # Only the brew service comes back by itself; anything else is gone for good.
    respawns = old.get("install") == "homebrew"
    deadline = clock() + (wait if respawns else 3.0)
    while clock() < deadline:
        e = engine_info(ports)
        if e is None and not respawns:
            return "free", None
        if e and not is_older(e["version"], version):
            return "replaced", e["url"]
        sleep(0.25)
    e = engine_info(ports)
    if e is None:
        return "free", None
    return ("replaced", e["url"]) if not is_older(e["version"], version) else ("stuck", e["url"])


def _launch_args():
    """How to re-launch DRAAI at login: the .pyz if we're running from one,
    else `python -m draai` from the folder that contains the package."""
    python = sys.executable or "/usr/bin/python3"
    argv0 = os.path.abspath(sys.argv[0])
    if argv0.endswith(".pyz"):
        args = [python, argv0, "--headless"]
        workdir = os.path.dirname(argv0)
    else:
        args = [python, "-m", "draai", "--headless"]
        workdir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return args, workdir


def install_autostart():
    if install_kind() == "homebrew":
        print("DRAAI was installed with Homebrew, so Homebrew runs it at login:")
        print("  brew services start draai")
        print("Updates:  brew upgrade draai")
        return
    plist_dir = os.path.join(os.path.expanduser("~"), "Library", "LaunchAgents")
    plist_path = os.path.join(plist_dir, "com.draai.player.plist")
    log_path = os.path.join(os.path.expanduser("~"), "Library", "Logs", "draai.log")
    args, workdir = _launch_args()
    prog = "".join("<string>%s</string>" % a for a in args)
    # ProcessType Interactive: without it launchd treats the agent as a background
    # daemon and throttles its CPU and I/O, which starves playback under load.
    plist = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
 "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.draai.player</string>
  <key>ProgramArguments</key>
  <array>%s</array>
  <key>WorkingDirectory</key><string>%s</string>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ProcessType</key><string>Interactive</string>
  <key>StandardOutPath</key><string>%s</string>
  <key>StandardErrorPath</key><string>%s</string>
</dict></plist>
""" % (prog, workdir, log_path, log_path)
    os.makedirs(plist_dir, exist_ok=True)
    with open(plist_path, "w") as f:
        f.write(plist)
    try:
        subprocess.run(["launchctl", "unload", plist_path], capture_output=True)
        subprocess.run(["launchctl", "load", "-w", plist_path], capture_output=True)
    except Exception:
        pass
    print("Installed. DRAAI now starts automatically when you log in,")
    print("running quietly in the background — no Terminal window needed.")
    print("Control panel:  http://localhost:%d" % PREFERRED_PORT)
    print("To undo:        python3 -m draai --uninstall-autostart")


def uninstall_autostart():
    plist_path = os.path.join(os.path.expanduser("~"), "Library",
                              "LaunchAgents", "com.draai.player.plist")
    try:
        subprocess.run(["launchctl", "unload", plist_path], capture_output=True)
    except Exception:
        pass
    if os.path.exists(plist_path):
        os.remove(plist_path)
        print("Removed. DRAAI no longer starts at login.")
    else:
        print("Nothing to remove — autostart was not installed.")
