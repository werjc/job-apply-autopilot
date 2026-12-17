#!/usr/bin/env python3
"""Preview-first SMTP sender for email applications.

Credentials come ONLY from environment variables:
  JOB_SMTP_HOST, JOB_SMTP_USER, JOB_SMTP_PASSWORD
Optional: JOB_SMTP_PORT (465), JOB_SMTP_FROM (defaults to user), JOB_SMTP_SSL (default 1)

Default behaviour is a dry-run preview. Nothing is sent until --send is passed explicitly.
Attachments are read locally; no candidate data is printed beyond file names and sizes.
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import os
import re
import smtplib
import sys
from email.message import EmailMessage
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def require_env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise SystemExit(f"Missing environment variable: {name}. Set it for this process only; never commit credentials.")
    return value


def clean_header(value: str, field: str) -> str:
    if "\r" in value or "\n" in value:
        raise SystemExit(f"{field} must not contain CR/LF. Refusing header injection.")
    return value.strip()


def parse_recipients(raw_values: list[str]) -> list[str]:
    out: list[str] = []
    for raw in raw_values:
        for item in raw.split(","):
            item = clean_header(item, "--to")
            if not item:
                continue
            if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", item):
                raise SystemExit(f"Invalid recipient address: {item!r}")
            if item not in out:
                out.append(item)
    if not out:
        raise SystemExit("At least one --to recipient is required.")
    return out


def build_message(sender: str, recipients: list[str], subject: str, body: str, attachments: list[Path], cc: list[str] | None = None) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = ", ".join(recipients)
    if cc:
        msg["Cc"] = ", ".join(cc)
    msg["Subject"] = subject
    msg.set_content(body)
    for path in attachments:
        ctype, encoding = mimetypes.guess_type(str(path))
        if ctype is None or encoding is not None:
            ctype = "application/octet-stream"
        maintype, subtype = ctype.split("/", 1)
        msg.add_attachment(path.read_bytes(), maintype=maintype, subtype=subtype, filename=path.name)
    return msg


def preview_obj(sender: str, recipients: list[str], subject: str, body: str, attachments: list[Path], mode: str) -> dict:
    return {
        "mode": mode,
        "from": sender,
        "to": recipients,
        "subject": subject,
        "body_chars": len(body),
        "body_first_line": body.splitlines()[0][:120] if body.splitlines() else "",
        "attachments": [{"name": p.name, "bytes": p.stat().st_size} for p in attachments],
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Preview-first SMTP email application sender.")
    ap.add_argument("--to", action="append", required=True, help="Recipient; repeat or comma-separate")
    ap.add_argument("--cc", action="append", default=[], help="Optional Cc")
    ap.add_argument("--subject", required=True)
    ap.add_argument("--body-file", required=True, help="UTF-8 plain-text body file")
    ap.add_argument("--attach", action="append", default=[], help="Attachment path; repeatable")
    ap.add_argument("--send", action="store_true", help="Actually send; without it only previews")
    ap.add_argument("--starttls", action="store_true", help="Use SMTP STARTTLS instead of implicit SSL")
    ap.add_argument("--dry-run", action="store_true", help="Explicit preview (same as omitting --send)")
    args = ap.parse_args(argv)

    subject = clean_header(args.subject, "--subject")
    if not subject:
        raise SystemExit("--subject must not be empty")
    recipients = parse_recipients(args.to)
    cc = parse_recipients(args.cc) if args.cc else []
    body_path = Path(args.body_file).expanduser()
    if not body_path.is_file():
        raise SystemExit(f"Body file not found: {body_path}")
    try:
        body = body_path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise SystemExit("Body file must be UTF-8 plain text")
    if not body.strip():
        raise SystemExit("Body file is empty")
    attachments: list[Path] = []
    for raw in args.attach:
        p = Path(raw).expanduser()
        if not p.is_file():
            raise SystemExit(f"Attachment not found: {p}")
        if p.stat().st_size == 0:
            raise SystemExit(f"Attachment is empty: {p}")
        attachments.append(p)

    user = require_env("JOB_SMTP_USER")
    sender = clean_header(os.environ.get("JOB_SMTP_FROM", "") or user, "JOB_SMTP_FROM")
    host = require_env("JOB_SMTP_HOST")
    port = int(os.environ.get("JOB_SMTP_PORT", "587" if args.starttls else "465"))
    actual_send = args.send and not args.dry_run
    print(json.dumps(preview_obj(sender, recipients, subject, body, attachments, "send" if actual_send else "preview_only"), ensure_ascii=False, indent=2))
    if not actual_send:
        print("Preview only. Nothing sent. Re-run with --send after checking recipient, subject, body and attachments.", file=sys.stderr)
        return 0

    password = require_env("JOB_SMTP_PASSWORD")
    msg = build_message(sender, recipients, subject, body, attachments, cc=cc or None)
    if args.starttls:
        with smtplib.SMTP(host, port, timeout=30) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            server.login(user, password)
            refused = server.send_message(msg)
            result = {"ok": not bool(refused), "refused": {str(k): v for k, v in (refused or {}).items()}}
    else:
        with smtplib.SMTP_SSL(host, port, timeout=30) as server:
            server.login(user, password)
            refused = server.send_message(msg)
            result = {"ok": not bool(refused), "refused": {str(k): v for k, v in (refused or {}).items()}}
    result["message_id"] = msg.get("Message-ID")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
