#!/usr/bin/env python3
"""Fail-closed privacy & credential scan for public repositories.

Usage:
    python scripts/privacy_scan.py . [--json] [--extended]
Exit code 0 = clean, 1 = findings, 2 = usage/read error.

The scanner reports category + file + line only; it never echoes the matched value.
It is a safety net, not a proof of anonymity: always inspect the Git tree and history.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

SKIP_DIRS = {".git", "node_modules", "__pycache__", ".pytest_cache", ".venv", "venv"}
BINARY_DOC_EXT = {
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
    ".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".heic", ".tif", ".tiff",
    ".zip", ".rar", ".7z", ".sqlite", ".db", ".p12", ".pfx", ".keystore",
}

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
ALLOWED_EMAIL_DOMAIN = re.compile(
    r"(?i)@(?:(?:[a-z0-9\-]+\.)*(?:example\.(?:com|org|net|test)|example|invalid|localhost)|users\.noreply\.github\.com)$"
)
PHONE_CN_RE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
ID_CN_RE = re.compile(
    r"(?<!\d)[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?!\d)"
)
WIN_USER_PATH_RE = re.compile(r"(?i)\b[A-Z]:\\Users\\(?!<|\$|%|USER|YOUR|\{)[^\\\s\"']+")

SECRET_RES = [
    ("private_key_header", re.compile(r"-----BEGIN (?:[A-Z ]+ )?PRIVATE KEY-----")),
    ("github_token", re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}")),
    ("openai_like_key", re.compile(r"sk-(?:proj-|svcacct-)?[A-Za-z0-9_\-]{20,}")),
    ("aws_access_key_id", re.compile(r"(?:AKIA|ASIA)[A-Z0-9]{16}")),
    ("slack_token", re.compile(r"xox[baprs]-[A-Za-z0-9\-]{10,}")),
    ("google_api_key", re.compile(r"AIza[0-9A-Za-z_\-]{35}")),
    ("stripe_secret", re.compile(r"\b(?:sk|rk)_live_[0-9a-zA-Z]{16,}")),
    ("discord_webhook", re.compile(r"https://(?:discord|discordapp)\.com/api/webhooks/\d+/[A-Za-z0-9_\-]+")),
    ("bearer_authorization", re.compile(r"(?i)Authorization\s*:\s*Bearer\s+[A-Za-z0-9._\-]{20,}")),
]
GENERIC_SECRET_RE = re.compile(
    r"(?i)\b(?:password|passwd|pwd|api[_-]?key|access[_-]?token|auth[_-]?code|authorization[_-]?code|client[_-]?secret|smtp[_-]?password|imap[_-]?password)\b"
    r"\s*[:=]\s*['\"]([^'\"\s]{8,})['\"]"
)
PLACEHOLDER_HINTS = ("<", ">", "$", "{", "}", "__", "your", "example", "placeholder", "redacted", "changeme", "app-password", "from-keyring")


def is_allowed_email(email: str) -> bool:
    return bool(ALLOWED_EMAIL_DOMAIN.search(email))


def scan_text(relpath: str, text: str) -> list[dict]:
    findings: list[dict] = []

    def add(lineno: int, category: str, detail: str) -> None:
        findings.append({"file": relpath, "line": lineno, "category": category, "detail": detail})

    lines = text.splitlines()
    # Regex patterns that can span lines (private key header is single-line, scan whole text for line numbers).
    for category, rx in SECRET_RES:
        for m in rx.finditer(text):
            lineno = text.count("\n", 0, m.start()) + 1
            add(lineno, category, "credential-shaped literal detected (value redacted)")
    for i, line in enumerate(lines, 1):
        for m in EMAIL_RE.finditer(line):
            if not is_allowed_email(m.group(0)):
                add(i, "email_address", "non-example email pattern detected (value redacted)")
        for m in PHONE_CN_RE.finditer(line):
            add(i, "cn_mobile_number", "Chinese mobile-number pattern detected (value redacted)")
        for m in ID_CN_RE.finditer(line):
            add(i, "cn_id_number_pattern", "18-digit Chinese ID-shaped pattern detected (value redacted)")
        for m in WIN_USER_PATH_RE.finditer(line):
            add(i, "local_user_path", "absolute Windows user-profile path detected")
        for m in GENERIC_SECRET_RE.finditer(line):
            value = m.group(1)
            low = value.lower()
            if any(h in low for h in PLACEHOLDER_HINTS) or set(value) <= {"*", "x", "X", "."}:
                continue
            add(i, "generic_secret_assignment", "non-placeholder quoted secret assignment detected (value redacted)")
    # De-duplicate exact location/category.
    seen = set()
    unique = []
    for f in findings:
        key = (f["file"], f["line"], f["category"])
        if key not in seen:
            seen.add(key)
            unique.append(f)
    return unique


def scan_path(root: Path, extended: bool = False) -> tuple[list[dict], int]:
    root = root.resolve()
    findings: list[dict] = []
    scanned = 0
    targets = [root] if root.is_file() else sorted(root.rglob("*"))
    for p in targets:
        if not p.is_file():
            continue
        rel = p.relative_to(root).as_posix() if root.is_dir() else p.name
        if root.is_dir() and any(part in SKIP_DIRS for part in p.relative_to(root).parts):
            continue
        ext = p.suffix.lower()
        if ext in BINARY_DOC_EXT:
            findings.append({"file": rel, "line": 0, "category": "binary_document", "detail": f"binary/document asset ({ext}) must not ship in a privacy-safe skill repo"})
            continue
        try:
            if p.stat().st_size > 8 * 1024 * 1024:
                findings.append({"file": rel, "line": 0, "category": "large_unscanned_file", "detail": "file larger than 8 MiB was not scanned"})
                continue
            raw = p.read_bytes()
        except OSError as exc:
            findings.append({"file": rel, "line": 0, "category": "unreadable_file", "detail": type(exc).__name__})
            continue
        if b"\x00" in raw[:8192]:
            findings.append({"file": rel, "line": 0, "category": "binary_file", "detail": "binary content is not allowed without manual review"})
            continue
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            # Try BOM-marked UTF-16/sig? Unusual text encodings are reported for manual review.
            findings.append({"file": rel, "line": 0, "category": "non_utf8_file", "detail": "non-UTF-8 file requires manual review"})
            continue
        scanned += 1
        findings.extend(scan_text(rel, text))
        if extended:
            # Metadata helpers: hidden control chars / very long base64-like blobs.
            if re.search(r"[A-Za-z0-9+/]{300,}={0,2}", text):
                findings.append({"file": rel, "line": 0, "category": "long_encoded_blob", "detail": "very long base64-like run requires manual review"})
    return findings, scanned


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Scan a public repository for personal data and secrets.")
    ap.add_argument("path", nargs="?", default=".")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--extended", action="store_true", help="Also flag long base64-like blobs")
    args = ap.parse_args(argv)
    root = Path(args.path)
    if not root.exists():
        print(f"Path not found: {root}", file=sys.stderr)
        return 2
    findings, scanned = scan_path(root, args.extended)
    if args.json:
        print(json.dumps({"ok": not findings, "scanned_text_files": scanned, "findings": findings}, ensure_ascii=False, indent=2))
    else:
        if not findings:
            print(f"Privacy scan clean: {scanned} text files scanned, 0 findings.")
        else:
            print(f"Privacy scan FAILED: {len(findings)} finding(s) in {scanned} scanned text files.")
            for f in findings:
                loc = f"{f['file']}:{f['line']}" if f["line"] else f["file"]
                print(f"  [{f['category']}] {loc} — {f['detail']}")
            print("Remove/sanitise the data and review git history. Do not paste secret values into issues.")
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
