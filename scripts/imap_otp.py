#!/usr/bin/env python3
"""Read-only IMAP helper for the mailbox owner: recent OTP codes / receipt summaries.

Credentials come ONLY from environment variables:
  JOB_IMAP_HOST, JOB_IMAP_USER, JOB_IMAP_PASSWORD
Optional: JOB_IMAP_PORT (default 993), JOB_IMAP_MAILBOX (default INBOX), JOB_IMAP_SSL (default 1)

Privacy: opens mailbox read-only, fetches with BODY.PEEK[] (does not mark messages read),
prints only headers + candidate codes (and optional short body with --show-body).
Never persist OTPs; never commit mailbox output. Use only with the mailbox owner's consent.
"""
from __future__ import annotations

import argparse
import email
import html
import imaplib
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from email.header import decode_header, make_header
from email.utils import parseaddr, parsedate_to_datetime

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def decode_mime(value: str | None) -> str:
    if not value:
        return ""
    try:
        return str(make_header(decode_header(value)))
    except Exception:
        parts = []
        for part, enc in decode_header(value):
            if isinstance(part, bytes):
                parts.append(part.decode(enc or "utf-8", errors="replace"))
            else:
                parts.append(part)
        return "".join(parts)


def strip_html(text: str) -> str:
    text = re.sub(r"(?is)<(script|style|head)[^>]*>.*?</\1>", " ", text)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def body_text(msg: email.message.Message) -> str:
    plain = None
    html_body = None
    for part in msg.walk():
        if part.is_multipart():
            continue
        disposition = (part.get_content_disposition() or "").lower()
        if disposition == "attachment":
            continue
        ctype = part.get_content_type()
        if ctype not in ("text/plain", "text/html"):
            continue
        try:
            payload = part.get_payload(decode=True) or b""
            charset = part.get_content_charset() or "utf-8"
            decoded = payload.decode(charset, errors="replace")
        except Exception:
            continue
        if ctype == "text/plain" and plain is None:
            plain = decoded
        elif ctype == "text/html" and html_body is None:
            html_body = strip_html(decoded)
    if plain:
        return re.sub(r"[ \t]+", " ", plain).strip()
    return html_body or ""


def extract_codes(subject: str, body: str) -> list[str]:
    text = subject + "\n" + body
    codes: list[str] = []
    context = re.compile(
        r"(?i)(?:验证码|校验码|动态码|一次性(?:密码|验证码|代码)|短信码|verification\s+code|security\s+code|one[-\s]?time\s+(?:password|code)|passcode|\botp\b|\bcode\b)"
        r"[^0-9]{0,40}([0-9]{4,8})(?![0-9])"
    )
    for m in context.finditer(text):
        code = m.group(1)
        # Exclude calendar years as the only fallback; contextual matches like "验证码 202612" are possible, keep them.
        if code not in codes:
            codes.append(code)
    if not codes:
        for m in re.finditer(r"(?<![0-9])([0-9]{4,8})(?![0-9])", text):
            code = m.group(1)
            if code not in codes and not re.match(r"^20[0-9]{2}$", code):
                codes.append(code)
    return codes[:6]


def message_timestamp(msg: email.message.Message) -> datetime | None:
    try:
        dt = parsedate_to_datetime(msg.get("Date", ""))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


def require_env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise SystemExit(f"Missing environment variable: {name}. Set it for this process only; never commit credentials.")
    return value


def fetch(sender: str = "", subject: str = "", minutes: int = 10, limit: int = 15,
          mailbox: str = "INBOX", show_body: bool = False) -> dict:
    host = require_env("JOB_IMAP_HOST")
    user = require_env("JOB_IMAP_USER")
    password = require_env("JOB_IMAP_PASSWORD")
    port = int(os.environ.get("JOB_IMAP_PORT", "993"))
    use_ssl = os.environ.get("JOB_IMAP_SSL", "1") not in ("0", "false", "False")
    if "/" in mailbox or "\r" in mailbox or "\n" in mailbox:
        raise SystemExit("Invalid mailbox name")
    sender_rx = re.compile(sender, re.I) if sender else None
    subject_rx = re.compile(subject, re.I) if subject else None
    now = datetime.now(timezone.utc)
    cutoff = now.timestamp() - max(1, minutes) * 60
    since = time.strftime("%d-%b-%Y", time.gmtime(cutoff))

    conn = imaplib.IMAP4_SSL(host, port, timeout=25) if use_ssl else imaplib.IMAP4(host, port, timeout=25)
    rows: list[dict] = []
    try:
        conn.login(user, password)
        status, _ = conn.select(mailbox, readonly=True)
        if status != "OK":
            raise RuntimeError("Could not select mailbox read-only")
        status, data = conn.search(None, f'(SINCE "{since}")')
        if status != "OK":
            raise RuntimeError("IMAP search failed")
        ids = (data[0] or b"").split()
        # Newest messages are at the end of the sequence set; fetch a bounded recent window.
        ids = ids[-max(limit * 5, 100):]
        for seq in reversed(ids):
            status, fetched = conn.fetch(seq, "(BODY.PEEK[])")
            if status != "OK" or not fetched:
                continue
            raw = next((item[1] for item in fetched if isinstance(item, tuple) and len(item) > 1), None)
            if not raw:
                continue
            msg = email.message_from_bytes(raw)
            ts = message_timestamp(msg)
            if ts is not None and ts.timestamp() < cutoff - 60:
                continue
            from_header = decode_mime(msg.get("From", ""))
            subject_text = decode_mime(msg.get("Subject", ""))
            if sender_rx and not sender_rx.search(from_header):
                continue
            if subject_rx and not subject_rx.search(subject_text):
                continue
            body = body_text(msg)
            row = {
                "from": from_header,
                "from_address": parseaddr(from_header)[1],
                "subject": subject_text,
                "date": ts.astimezone().isoformat(timespec="seconds") if ts else (msg.get("Date", "") or ""),
                "codes": extract_codes(subject_text, body),
            }
            if show_body:
                row["body_excerpt"] = body[:800]
            rows.append(row)
            if len(rows) >= limit:
                break
    finally:
        try:
            conn.logout()
        except Exception:
            pass
    return {"ok": True, "mailbox": mailbox, "minutes": minutes, "count": len(rows), "messages": rows}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Read-only IMAP OTP / receipt reader (owner's mailbox only).")
    ap.add_argument("--sender", default="", help="Case-insensitive regex/substring matched on From header")
    ap.add_argument("--subject", default="", help="Case-insensitive regex/substring matched on Subject header")
    ap.add_argument("--minutes", type=int, default=10)
    ap.add_argument("--limit", type=int, default=15)
    ap.add_argument("--mailbox", default=os.environ.get("JOB_IMAP_MAILBOX", "INBOX"))
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--show-body", action="store_true", help="Include short plain-text excerpt; can contain personal data")
    args = ap.parse_args(argv)
    if args.minutes < 1 or args.limit < 1:
        raise SystemExit("--minutes and --limit must be positive")
    result = fetch(args.sender, args.subject, args.minutes, args.limit, args.mailbox, args.show_body)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    elif not result["messages"]:
        print("No matching messages in the requested window.")
    else:
        for m in result["messages"]:
            codes = ",".join(m["codes"]) if m["codes"] else "-"
            print(f"[{m['date']}] {m['from'][:70]} | {m['subject'][:100]} | codes={codes}")
            if args.show_body and m.get("body_excerpt"):
                print("  " + re.sub(r"\s+", " ", m["body_excerpt"])[:800])
    return 0 if result["messages"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
