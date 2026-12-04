"""DRAAI entry point:  python3 -m draai   (and the packaged draai.pyz)."""
import atexit
import signal
import sys
import threading
import time
import webbrowser

from draai import __version__, state
from draai.constants import APP_NAME, PREFERRED_PORT
from draai.config import load_config
from draai.library import scan_all
from draai.backends import load_positions, refresh_speakers
from draai.server import DraaiServer, Handler
from draai.install import (engine_info, install_autostart, is_older, replace_engine,
                           uninstall_autostart)
from draai.local import local_shutdown
from draai.listening import load_listening, load_trackinfo, start_watcher


def _install_signal_handlers():
    """launchd / brew services / kill send SIGTERM (or SIGHUP): stop every
    ffmpeg first, then exit cleanly. (A SIGKILL can't be caught; no
    parent-death guard is attempted since that needs non-stdlib tricks.)"""
    def _bye(signum, frame):
        local_shutdown()
        sys.exit(0)
    for name in ("SIGTERM", "SIGHUP"):
        sig = getattr(signal, name, None)
        if sig is not None:
            try:
                signal.signal(sig, _bye)
            except (ValueError, OSError):
                pass


def main():
    if "--version" in sys.argv:
        print("%s %s" % (APP_NAME, __version__))
        return
    if "--install-autostart" in sys.argv:
        install_autostart()
        return
    if "--uninstall-autostart" in sys.argv:
        uninstall_autostart()
        return
    if "--headless" not in sys.argv:
        running = engine_info()
        if running and is_older(running["version"], __version__):
            # e.g. a source engine left running across a `brew upgrade`
            print("DRAAI %s is running. Switching to %s..." % (running["version"], __version__))
            outcome, url = replace_engine(running, __version__)
            if outcome != "free":
                if outcome == "stuck":
                    print("The older DRAAI didn't stop, so opening that one. Quit it and run draai again.")
                print("Opening %s" % url)
                webbrowser.open(url)
                return
        elif running:
            print("DRAAI is already running. Opening %s" % running["url"])
            webbrowser.open(running["url"])
            return
    load_config()
    load_positions()
    load_listening()
    load_trackinfo()

    httpd = None
    for port in range(PREFERRED_PORT, PREFERRED_PORT + 20):
        try:
            httpd = DraaiServer(("0.0.0.0", port), Handler)
            state.server_port = port
            break
        except OSError:
            continue
    if httpd is None:
        print("Could not find a free port to run on. Is the app already running?")
        sys.exit(1)

    url = "http://localhost:%d" % state.server_port
    print()
    print("  %s %s" % (APP_NAME, __version__))
    print("  " + "-" * len(APP_NAME))
    print("  Control panel:  %s" % url)
    print()
    print("  Keep this window open while music is playing — the speakers")
    print("  stream the files from your Mac through this app.")
    print()
    print("  If macOS asks whether Python may accept incoming network")
    print("  connections, click Allow (the speakers need it to fetch music).")
    print()
    print("  Press Ctrl+C to quit.")
    print()

    _install_signal_handlers()
    atexit.register(local_shutdown)       # never leave an ffmpeg playing in a headset

    # Warm up in the background so the page has data quickly.
    def warmup():
        scan_all()
        # discovery can be slow right after boot — retry a few times
        # (Mac outputs are always "found", so wait for a real network speaker)
        for _ in range(4):
            found, _err = refresh_speakers()
            if any(s.get("backend") in ("sonos", "cast") for s in found):
                break
            time.sleep(4)
    threading.Thread(target=warmup, daemon=True).start()
    start_watcher()   # credits time listened per track, browser or not

    if "--headless" not in sys.argv:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nBye!")
        local_shutdown()


if __name__ == "__main__":
    main()
