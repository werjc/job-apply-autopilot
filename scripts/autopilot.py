#!/usr/bin/env python3
"""Private workspace + durable job queue helpers for Job Apply Autopilot.

Standard library only. Never stores credentials or reads candidate materials.
Run `python scripts/autopilot.py --help` for commands.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
from datetime import date, datetime
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = ROOT / "templates"

JOB_COLUMNS = [
    "lead_id", "found_at", "company", "title", "family", "location", "work_mode",
    "seniority", "cohort", "source", "source_url", "apply_url", "deadline",
    "priority", "status", "resume_variant", "blocker", "next_action", "notes",
    "applied_at", "current_stage",
]
LOG_COLUMNS = [
    "attempt_at", "company", "title", "apply_url", "channel", "status", "evidence",
    "resume_variant", "answers_used", "confirmation_url", "confirmation_text",
    "notes", "idempotency_key",
]
FOLLOW_COLUMNS = ["due_date", "company", "title", "stage", "next_action", "notes", "status"]

JOB_TEMPLATE_ROW = {
    "lead_id": "", "found_at": "", "company": "", "title": "", "family": "unknown",
    "location": "unknown", "work_mode": "unknown", "seniority": "unknown", "cohort": "unknown",
    "source": "manual", "source_url": "", "apply_url": "", "deadline": "unknown",
    "priority": "P2", "status": "new", "resume_variant": "", "blocker": "",
    "next_action": "", "notes": "", "applied_at": "", "current_stage": "",
}


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def norm(value: str | None) -> str:
    return re.sub(r"\s+", " ", (value or "").strip()).casefold()


def load_json(path: Path, default):
    if not path.exists():
        return default
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def write_json_atomic(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(obj, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def write_csv_atomic(path: Path, columns: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8-sig", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=columns, extrasaction="ignore", lineterminator="\r\n")
            writer.writeheader()
            for row in rows:
                clean = {c: ("" if row.get(c) is None else str(row.get(c, ""))) for c in columns}
                writer.writerow(clean)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def read_csv(path: Path, columns: list[str]) -> list[dict]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        missing = [c for c in columns if c not in (reader.fieldnames or [])]
        if missing:
            raise ValueError(f"{path} missing columns: {missing}")
        return [{c: (row.get(c) or "") for c in columns} for row in reader]


def ensure_workspace(target: Path) -> None:
    if not (target / "workspace.json").is_file():
        raise SystemExit(f"Not an initialized private workspace: {target}. Run `init --dir PATH` first.")


def slug_hash(name: str) -> str:
    return hashlib.sha1(name.encode("utf-8")).hexdigest()[:8]


def make_slug(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug or f"src-{slug_hash(name)}"


def cmd_init(args) -> int:
    target = Path(args.dir).expanduser().resolve()
    if (target / "workspace.json").exists():
        raise SystemExit(f"Refusing to overwrite existing workspace: {target}")
    if target.exists() and any(target.iterdir()):
        raise SystemExit(f"Target directory is not empty: {target}. Choose a new/empty directory.")
    target.mkdir(parents=True, exist_ok=True)
    for sub in ["profile", "materials", "sources", "data", "adapters", "reports"]:
        (target / sub).mkdir(parents=True, exist_ok=True)

    copies = {
        TEMPLATES / "candidate.template.json": target / "profile" / "candidate.json",
        TEMPLATES / "answers.template.json": target / "profile" / "answers.json",
        TEMPLATES / "policy.template.json": target / "profile" / "policy.json",
    }
    for src, dst in copies.items():
        if not src.is_file():
            raise SystemExit(f"Template missing: {src}")
        shutil.copyfile(src, dst)

    write_json_atomic(target / "workspace.json", {
        "schema_version": 1,
        "created_at": now_iso(),
        "browser": {"cdp_port": 9222, "profile_dir": "browser-profile"},
        "paths": {
            "job_pool": "data/job_pool.csv",
            "application_log": "data/application_log.csv",
            "follow_up": "data/follow_up.csv",
            "sources": "sources/sources.json",
        },
        "privacy": "Private workspace. Never commit real profile, materials, source URLs or browser data.",
    })
    write_json_atomic(target / "sources" / "sources.json", {"schema_version": 1, "sources": []})
    write_csv_atomic(target / "data" / "job_pool.csv", JOB_COLUMNS, [])
    write_csv_atomic(target / "data" / "application_log.csv", LOG_COLUMNS, [])
    write_csv_atomic(target / "data" / "follow_up.csv", FOLLOW_COLUMNS, [])
    (target / "materials" / ".gitkeep").write_text("", encoding="utf-8")
    (target / "adapters" / ".gitkeep").write_text("", encoding="utf-8")
    (target / "reports" / ".gitkeep").write_text("", encoding="utf-8")

    (target / ".gitignore").write_text(
        "# Private job-search workspace — keep out of public repos\n"
        ".env\n.env.*\n*.env\nprofile/\nmaterials/\nsources/\ndata/\nadapters/\nreports/\n"
        "browser-profile/\nbrowser-profile-*/\n*.pdf\n*.docx\n*.xlsx\n*.jpg\n*.jpeg\n*.png\n"
        "*.cookie\n*.cookies\n*.har\n*.sqlite\n*.db\n*.log\n*.bak\n__pycache__/\n",
        encoding="utf-8",
    )
    (target / "README_PRIVATE.md").write_text(
        "# Private Job Workspace\n\n"
        "1. Fill `profile/candidate.json`, `profile/answers.json`, `profile/policy.json`.\n"
        "2. Put real resumes/attachments under `materials/`; paths are relative to this workspace.\n"
        "3. Register your own sources with `autopilot.py add-source --dir . ...`.\n"
        "4. Start the dedicated browser with `browser_launch.py --profile-dir ./browser-profile`.\n"
        "5. Never publish this directory. Never put passwords/OTP/cookie values here except explicit private answers.\n",
        encoding="utf-8",
    )
    print(json.dumps({"ok": True, "workspace": str(target), "next": "edit profile/*.json then add-source"}, ensure_ascii=False))
    return 0


def cmd_add_source(args) -> int:
    ws = Path(args.dir).expanduser().resolve()
    ensure_workspace(ws)
    path = ws / "sources" / "sources.json"
    data = load_json(path, {"schema_version": 1, "sources": []})
    sources = data.setdefault("sources", [])
    url = (args.url or "").strip()
    if url and not re.match(r"^https?://", url, re.I):
        raise SystemExit("--url must start with http:// or https://")
    if args.kind != "ai_discovery" and not url and not args.query:
        raise SystemExit("Provide --url for this source kind (or use --kind ai_discovery with --query).")
    sid = args.id or make_slug(args.name)
    existing = next((s for s in sources if s.get("id") == sid or s.get("name") == args.name), None)
    stamp = now_iso()
    if existing:
        existing.update({
            "id": sid, "name": args.name, "kind": args.kind, "url": url,
            "query": args.query or "", "enabled": not args.disabled,
            "notes": args.notes or existing.get("notes", ""), "updated_at": stamp,
        })
        action = "updated"
    else:
        existing = {
            "id": sid, "name": args.name, "kind": args.kind, "url": url,
            "query": args.query or "", "enabled": not args.disabled,
            "notes": args.notes or "", "added_at": stamp, "updated_at": stamp,
        }
        sources.append(existing)
        action = "added"
    data["updated_at"] = stamp
    write_json_atomic(path, data)
    print(json.dumps({"ok": True, "action": action, "source": existing}, ensure_ascii=False))
    return 0


def cmd_sources(args) -> int:
    ws = Path(args.dir).expanduser().resolve()
    ensure_workspace(ws)
    sources = load_json(ws / "sources" / "sources.json", {"sources": []}).get("sources", [])
    if args.json:
        print(json.dumps(sources, ensure_ascii=False, indent=2))
        return 0
    if not sources:
        print("No sources registered. Use add-source with a source owned by you.")
        return 0
    for s in sources:
        print(f"{s.get('id')}  {s.get('kind')}  enabled={s.get('enabled', True)}  {s.get('name')}  {s.get('url') or s.get('query', '')}")
    return 0


def parse_deadline(value: str) -> date | None:
    value = (value or "").strip()
    if not re.match(r"^\d{4}-\d{2}-\d{2}", value):
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def cmd_next(args) -> int:
    ws = Path(args.dir).expanduser().resolve()
    ensure_workspace(ws)
    rows = read_csv(ws / "data" / "job_pool.csv", JOB_COLUMNS)
    today = date.fromisoformat(args.today) if args.today else date.today()
    active = {"new", "queued"}
    pri_rank = {"p0": 0, "high": 0, "p1": 1, "medium": 1, "p2": 2, "low": 2}
    candidates = []
    for row in rows:
        if norm(row["status"]) not in active:
            continue
        dl = parse_deadline(row["deadline"])
        if dl and dl < today:
            continue
        candidates.append(row)
    candidates.sort(key=lambda r: (
        pri_rank.get(norm(r["priority"]), 9),
        parse_deadline(r["deadline"]) or date.max,
        r["found_at"],
    ))
    selected = candidates[: max(0, args.limit)]
    if args.json:
        print(json.dumps(selected, ensure_ascii=False, indent=2))
    elif not selected:
        print("No eligible new/queued jobs.")
    else:
        for r in selected:
            print(f"{r['priority']:<3} deadline={r['deadline'] or 'unknown':<12} {r['company']} | {r['title']} | {r['location']} | {r['apply_url']}")
    return 0


def cmd_log(args) -> int:
    ws = Path(args.dir).expanduser().resolve()
    ensure_workspace(ws)
    status = args.status.strip().lower()
    if status in {"submitted", "receipt_confirmed"} and not args.evidence.strip():
        raise SystemExit("Evidence is required for submitted/receipt_confirmed status.")
    if not args.evidence.strip():
        raise SystemExit("--evidence is required; record what was actually observed.")
    attempt_at = args.attempt_at or now_iso()
    log_path = ws / "data" / "application_log.csv"
    logs = read_csv(log_path, LOG_COLUMNS)
    key = (args.idempotency_key or "").strip()
    if key and any(r["idempotency_key"] == key for r in logs):
        print(json.dumps({"ok": True, "duplicate": True, "message": "idempotency_key already logged; no changes."}, ensure_ascii=False))
        return 0
    log_row = {
        "attempt_at": attempt_at, "company": args.company.strip(), "title": args.title.strip(),
        "apply_url": args.apply_url or "", "channel": args.channel, "status": status,
        "evidence": args.evidence.strip(), "resume_variant": args.resume_variant or "",
        "answers_used": args.answers_used or "", "confirmation_url": args.confirmation_url or "",
        "confirmation_text": args.confirmation_text or "", "notes": args.notes or "",
        "idempotency_key": key,
    }
    logs.append(log_row)

    pool_path = ws / "data" / "job_pool.csv"
    pool = read_csv(pool_path, JOB_COLUMNS)
    target_row = next((r for r in pool if norm(r["company"]) == norm(args.company) and norm(r["title"]) == norm(args.title)), None)
    default_status_map = {
        "submitted": "submitted", "receipt_confirmed": "submitted", "failed": "failed",
        "needs_user": "needs_user", "draft": "in_progress",
    }
    pool_status = args.pool_status or default_status_map.get(status, status)
    if target_row is None:
        target_row = dict(JOB_TEMPLATE_ROW)
        target_row.update({
            "lead_id": "log-" + slug_hash(norm(args.company) + "|" + norm(args.title)),
            "found_at": attempt_at[:10], "company": args.company.strip(), "title": args.title.strip(),
            "family": args.family or "unknown", "location": args.location or "unknown",
            "source": "manual", "source_url": args.apply_url or "", "apply_url": args.apply_url or "",
            "resume_variant": args.resume_variant or "", "notes": "Created by autopilot log.",
        })
        pool.append(target_row)
    target_row["status"] = pool_status
    if args.stage:
        target_row["current_stage"] = args.stage
    elif status in {"submitted", "receipt_confirmed"} and not target_row.get("current_stage"):
        target_row["current_stage"] = "Applied"
    if status in {"submitted", "receipt_confirmed"}:
        target_row["applied_at"] = attempt_at
        target_row["blocker"] = ""
    if args.blocker is not None:
        target_row["blocker"] = args.blocker
    if args.next_action:
        target_row["next_action"] = args.next_action
    if args.location:
        target_row["location"] = args.location
    if args.resume_variant:
        target_row["resume_variant"] = args.resume_variant
    if target_row["status"] == "submitted" and not args.blocker:
        target_row["blocker"] = ""
    # Preserve observations without writing secrets into pool notes.
    existing_notes = target_row.get("notes", "")
    if args.pool_note:
        target_row["notes"] = (existing_notes + " | " if existing_notes else "") + args.pool_note

    write_csv_atomic(log_path, LOG_COLUMNS, logs)
    write_csv_atomic(pool_path, JOB_COLUMNS, pool)
    print(json.dumps({
        "ok": True, "log_rows": len(logs), "pool_rows": len(pool),
        "pool_status": target_row["status"], "idempotency_key": key,
    }, ensure_ascii=False))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="autopilot.py", description="Private job-application workspace manager (no personal data bundled).")
    sub = p.add_subparsers(dest="command", required=True)

    pi = sub.add_parser("init", help="Create a new private workspace from placeholders")
    pi.add_argument("--dir", required=True)
    pi.set_defaults(func=cmd_init)

    pa = sub.add_parser("add-source", help="Register or update a job source you are allowed to use")
    pa.add_argument("--dir", required=True)
    pa.add_argument("--name", required=True)
    pa.add_argument("--kind", default="manual", choices=["feishu_base", "beisen", "moka", "public_feed", "company_site", "email", "ai_discovery", "manual"])
    pa.add_argument("--url", default="")
    pa.add_argument("--query", default="", help="Search prompt for ai_discovery sources")
    pa.add_argument("--notes", default="")
    pa.add_argument("--id", default="")
    pa.add_argument("--disabled", action="store_true")
    pa.set_defaults(func=cmd_add_source)

    ps = sub.add_parser("sources", help="List registered sources")
    ps.add_argument("--dir", required=True)
    ps.add_argument("--json", action="store_true")
    ps.set_defaults(func=cmd_sources)

    pn = sub.add_parser("next", help="Pick eligible new/queued jobs by priority and deadline")
    pn.add_argument("--dir", required=True)
    pn.add_argument("--limit", type=int, default=10)
    pn.add_argument("--today", default="", help="Override date YYYY-MM-DD for deterministic filtering")
    pn.add_argument("--json", action="store_true")
    pn.set_defaults(func=cmd_next)

    pl = sub.add_parser("log", help="Append an idempotent application attempt and update job queue")
    pl.add_argument("--dir", required=True)
    pl.add_argument("--company", required=True)
    pl.add_argument("--title", required=True)
    pl.add_argument("--apply-url", default="")
    pl.add_argument("--channel", default="unknown")
    pl.add_argument("--status", required=True, choices=["draft", "submitted", "receipt_confirmed", "failed", "needs_user"])
    pl.add_argument("--evidence", required=True, help="Short observed evidence; no OTP/password/cookie values")
    pl.add_argument("--resume-variant", default="")
    pl.add_argument("--answers-used", default="")
    pl.add_argument("--confirmation-url", default="")
    pl.add_argument("--confirmation-text", default="")
    pl.add_argument("--notes", default="")
    pl.add_argument("--attempt-at", default="")
    pl.add_argument("--idempotency-key", default="")
    pl.add_argument("--pool-status", default="", help="Override job status (e.g. duplicate/skipped)")
    pl.add_argument("--stage", default="")
    pl.add_argument("--blocker", default=None)
    pl.add_argument("--next-action", default="")
    pl.add_argument("--pool-note", default="")
    pl.add_argument("--family", default="")
    pl.add_argument("--location", default="")
    pl.set_defaults(func=cmd_log)
    return p


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args) or 0)


if __name__ == "__main__":
    raise SystemExit(main())
