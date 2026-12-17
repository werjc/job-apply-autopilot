#!/usr/bin/env python3
"""Launch (or reuse) a dedicated Chromium instance with remote debugging enabled.

Only stdlib. No cookies/passwords are read or exported. The browser profile stays local;
the user signs in manually in the opened window. Never pass a personal daily-use profile.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def probe(host: str, port: int, timeout: float = 1.5) -> dict | None:
    try:
        with urllib.request.urlopen(f"http://{host}:{port}/json/version", timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception:
        return None


def find_browser(explicit: str | None = None) -> str:
    if explicit:
        p = Path(explicit).expanduser()
        if p.is_file():
            return str(p)
        raise SystemExit(f"Browser not found: {p}")
    system = platform.system()
    candidates: list[str] = []
    if system == "Windows":
        roots = [os.environ.get("PROGRAMFILES"), os.environ.get("PROGRAMFILES(X86)"), os.environ.get("LOCALAPPDATA")]
        rels = [
            r"Google\Chrome\Application\chrome.exe",
            r"Microsoft\Edge\Application\msedge.exe",
            r"Chromium\Application\chrome.exe",
        ]
        for root in roots:
            if root:
                for rel in rels:
                    candidates.append(os.path.join(root, rel))
        for name in ("chrome.exe", "msedge.exe", "chromium.exe", "chrome", "chromium"):
            found = shutil.which(name)
            if found:
                candidates.append(found)
    elif system == "Darwin":
        candidates = [
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Chromium.app/Contents/MacOS/Chromium",
            "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        ]
    else:
        for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge"):
            found = shutil.which(name)
            if found:
                candidates.append(found)
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return candidate
    raise SystemExit("Chromium browser not found. Pass --browser /path/to/chrome.exe")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Launch a dedicated Chromium with CDP for job-application automation.")
    ap.add_argument("--host", default="127.0.0.1", help="CDP bind host; keep loopback unless you understand the risk")
    ap.add_argument("--port", type=int, default=9222)
    ap.add_argument("--profile-dir", default=".autopilot-browser-profile", help="Dedicated local profile directory (never a daily-use profile)")
    ap.add_argument("--browser", default=None, help="Explicit browser executable path")
    ap.add_argument("--url", action="append", default=[], help="URL(s) to open")
    ap.add_argument("--headless", action="store_true", help="Not recommended for interactive OTP/slider tasks")
    ap.add_argument("--start-timeout", type=float, default=20.0)
    ap.add_argument("--reuse", action="store_true", default=True, help="Reuse an existing CDP endpoint on this port (default)")
    args = ap.parse_args(argv)

    if args.host not in ("127.0.0.1", "localhost", "::1"):
        print("Warning: CDP exposes full browser control. Prefer a loopback bind host.", file=sys.stderr)
    existing = probe(args.host, args.port)
    if existing and args.reuse:
        print(json.dumps({"launched": False, "reused": True, "host": args.host, "port": args.port, "browser": existing.get("Browser"), "webSocketDebuggerUrl": existing.get("webSocketDebuggerUrl")}, ensure_ascii=False, indent=2))
        return 0
    if existing and not args.reuse:
        raise SystemExit(f"Port {args.port} already has a CDP endpoint; choose another --port")

    browser = find_browser(args.browser)
    profile_dir = Path(args.profile_dir).expanduser().resolve()
    profile_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        browser,
        f"--remote-debugging-port={args.port}",
        f"--remote-debugging-address={args.host}",
        f"--user-data-dir={profile_dir}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-features=Translate",
        "--disable-sync",
    ]
    if args.headless:
        cmd.append("--headless=new")
    cmd.extend(args.url or ["about:blank"])
    kwargs = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if platform.system() == "Windows":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    else:
        kwargs["start_new_session"] = True
    proc = subprocess.Popen(cmd, **kwargs)
    deadline = time.time() + args.start_timeout
    version = None
    while time.time() < deadline:
        version = probe(args.host, args.port)
        if version:
            break
        if proc.poll() is not None:
            raise SystemExit(f"Browser exited early with code {proc.returncode}. Check the executable and port.")
        time.sleep(0.4)
    if not version:
        raise SystemExit("CDP endpoint did not become ready before timeout.")
    info = {
        "launched": True,
        "reused": False,
        "pid": proc.pid,
        "host": args.host,
        "port": args.port,
        "profile_dir": str(profile_dir),
        "browser": version.get("Browser"),
        "webSocketDebuggerUrl": version.get("webSocketDebuggerUrl"),
        "reminder": "Sign in yourself in this dedicated browser window. Do not share this profile or commit it.",
    }
    print(json.dumps(info, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
