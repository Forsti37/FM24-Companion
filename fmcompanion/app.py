"""Desktop launcher: start the server in the background and open the UI in its own window.

    pythonw -m fmcompanion.app          start (or reuse) the server, show a loading window, open the app window
    pythonw -m fmcompanion.app --stop   stop a running server

The Start-menu shortcuts (scripts/install_app.ps1) call these. The server keeps the read-only rules of
server.py; this module only starts/stops it and opens a browser window in app mode (Edge, else Chrome,
else the default browser).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

PORT = 8770
URL = f"http://127.0.0.1:{PORT}"
ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("FMC_DATA") or ROOT / "data")
BROWSERS = [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"]


def running() -> bool:
    try:
        with urllib.request.urlopen(urllib.request.Request(URL + "/api/status", headers={"X-FMC": "1"}), timeout=2) as r:
            return r.status == 200
    except Exception:
        return False


def start_server() -> subprocess.Popen:
    DATA.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, FMC_DATA=str(DATA))
    exe = Path(sys.executable)
    py = exe.with_name("python.exe") if exe.name.lower() == "pythonw.exe" else exe
    log = open(DATA / "server.log", "a", encoding="utf-8")
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    bundled = (ROOT / "python" / "python.exe").exists()         # release ZIP: ignore any user site-packages
    return subprocess.Popen([str(py), "-u"] + (["-s"] if bundled else []) + ["-m", "fmcompanion.cli", "serve"],
                            cwd=str(ROOT), env=env,
                            stdout=log, stderr=subprocess.STDOUT, creationflags=flags)


def open_window() -> None:
    """Open the app in your default browser. FMC_APP_WINDOW=1 opens Edge's separate app window instead."""
    if os.environ.get("FMC_APP_WINDOW") == "1":
        for b in BROWSERS:
            if Path(b).exists():
                profile = DATA / "app-window"
                subprocess.Popen([b, f"--app={URL}", f"--user-data-dir={profile}", "--window-size=1500,950"])
                return
    webbrowser.open(URL)


def wait_with_splash(proc: subprocess.Popen, timeout: float = 600) -> bool:
    """Small 'loading' window while the server reads the latest snapshot (~1 min for 335k players)."""
    try:
        import tkinter as tk
    except Exception:
        tk = None
    t0 = time.time()
    if tk is None:
        while time.time() - t0 < timeout and proc.poll() is None:
            if running():
                return True
            time.sleep(1)
        return running()
    root = tk.Tk()
    root.title("FM24 Companion")
    root.geometry("380x120")
    root.resizable(False, False)
    ico = ROOT / "fmcompanion" / "web" / "app.ico"
    if ico.exists():
        try:
            root.iconbitmap(str(ico))
        except Exception:
            pass
    tk.Label(root, text="FM24 Companion", font=("Segoe UI", 14, "bold")).pack(pady=(18, 4))
    msg = tk.Label(root, text="Loading the latest snapshot …", font=("Segoe UI", 10))
    msg.pack()
    result = {"ok": False}

    def tick():
        if running():
            result["ok"] = True
            root.destroy()
            return
        if proc.poll() is not None:
            msg.config(text=f"The server stopped (see {DATA / 'server.log'}).")
            return
        if time.time() - t0 > timeout:
            msg.config(text="Still loading after 10 minutes — see server.log.")
            return
        msg.config(text=f"Loading the latest snapshot … {int(time.time() - t0)} s")
        root.after(1000, tick)

    root.after(500, tick)
    root.mainloop()
    return result["ok"]


def stop() -> None:
    try:
        req = urllib.request.Request(URL + "/api/quit", data=b"{}", method="POST",
                                     headers={"Content-Type": "application/json", "X-FMC": "1"})
        urllib.request.urlopen(req, timeout=5).read()
    except Exception:
        pass


def main(argv: list[str]) -> int:
    if "--stop" in argv:
        stop()
        return 0
    if not running():
        proc = start_server()
        if not wait_with_splash(proc):
            return 1
    open_window()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
