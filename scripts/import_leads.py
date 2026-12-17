#!/usr/bin/env python3
"""Normalize agent/CSV-derived leads from JSON/JSONL into a private workspace queue.

Input: JSON array, {"leads":[...]}, or JSON Lines. Minimal required fields per lead:
  company, title
Recommended: apply_url, source_url, location, family, priority, deadline (YYYY-MM-DD or unknown),
              cohort, work_mode, seniority, resume_variant, notes.
Missing fields are filled with conservative defaults; no facts are invented.
Duplicates against existing leads are detected by normalized company + title and skipped.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import autopilot as ap  # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

URL_FIELDS = ("source_url", "apply_url")
PRIORITY_MAP = {"p0": "P0", "high": "P0", "高": "P0", "p1": "P1", "medium": "P1", "中": "P1", "p2": "P2", "low": "P2", "低": "P2", "p3": "P3"}


def load_leads(path: Path) -> list:
    text = path.read_text(encoding="utf-8-sig")
    stripped = text.strip()
    if not stripped:
        return []
    try:
        data = json.loads(stripped)
        if isinstance(data, dict):
            if isinstance(data.get("leads"), list):
                return data["leads"]
            raise ValueError('JSON object input must contain a "leads" array')
        if isinstance(data, list):
            return data
        raise ValueError("JSON input must be an array or {leads:[...]}")
    except json.JSONDecodeError:
        leads = []
        for lineno, line in enumerate(stripped.splitlines(), 1):
            if not line.strip():
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid JSON on line {lineno}: {exc.msg}") from None
            if not isinstance(item, dict):
                raise ValueError(f"Line {lineno} is not a JSON object")
            leads.append(item)
        return leads


def clean_value(value) -> str:
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    return str(value).strip()


def make_lead(raw: dict, source_name: str, source_url: str, today: str) -> dict:
    if not isinstance(raw, dict):
        raise ValueError("lead entry is not an object")
    row = dict(ap.JOB_TEMPLATE_ROW)
    row.update({
        "found_at": today,
        "source": source_name or clean_value(raw.get("source")) or "manual",
        "status": "new",
    })
    for col in ap.JOB_COLUMNS:
        if col in raw and raw[col] is not None:
            value = clean_value(raw[col])
            if value != "":
                row[col] = value
    row["company"] = clean_value(raw.get("company"))
    row["title"] = clean_value(raw.get("title"))
    if not row["company"]:
        raise ValueError("missing company")
    if not row["title"]:
        raise ValueError("missing title")
    if not row.get("source_url") and source_url:
        row["source_url"] = source_url
    for field in URL_FIELDS:
        val = row.get(field, "")
        if val and not re.match(r"^https?://", val, re.I):
            raise ValueError(f"{field} must start with http:// or https://")
    deadline = row.get("deadline", "")
    if deadline and deadline.lower() != "unknown":
        if not re.match(r"^\d{4}-\d{2}-\d{2}$", deadline):
            raise ValueError("deadline must be YYYY-MM-DD or unknown")
        try:
            date.fromisoformat(deadline)
        except ValueError:
            raise ValueError("deadline is not a valid calendar date")
    priority = row.get("priority") or "P2"
    row["priority"] = PRIORITY_MAP.get(priority.casefold(), priority)
    row["status"] = "new"
    row["applied_at"] = ""
    row["current_stage"] = ""
    if not row.get("lead_id"):
        row["lead_id"] = "lead-" + ap.slug_hash(ap.norm(row["company"]) + "|" + ap.norm(row["title"]) + "|" + (row.get("apply_url") or row.get("source_url") or ""))
    return {c: row.get(c, "") for c in ap.JOB_COLUMNS}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Import normalized job leads from JSON/JSONL into a private workspace.")
    parser.add_argument("--dir", required=True, help="Initialized private workspace")
    parser.add_argument("--file", required=True, help="Normalized leads JSON/JSONL file")
    parser.add_argument("--source-name", default="", help="Override source label for every imported lead")
    parser.add_argument("--source-url", default="", help="Default source_url for rows without one")
    parser.add_argument("--report", default="", help="Optional JSON report path (private workspace)")
    args = parser.parse_args(argv)
    ws = Path(args.dir).expanduser().resolve()
    ap.ensure_workspace(ws)
    if args.source_url and not re.match(r"^https?://", args.source_url, re.I):
        raise SystemExit("--source-url must start with http:// or https://")
    src_file = Path(args.file).expanduser().resolve()
    if not src_file.is_file():
        raise SystemExit(f"Input file not found: {src_file}")
    try:
        raw_leads = load_leads(src_file)
    except ValueError as exc:
        raise SystemExit(str(exc))
    pool_path = ws / "data" / "job_pool.csv"
    rows = ap.read_csv(pool_path, ap.JOB_COLUMNS)
    existing = {(ap.norm(r["company"]), ap.norm(r["title"])): r for r in rows}
    seen_ids = {r["lead_id"] for r in rows if r["lead_id"]}
    today = datetime.now().astimezone().date().isoformat()
    added, duplicates, invalid = [], [], []
    for idx, raw in enumerate(raw_leads):
        try:
            lead = make_lead(raw, args.source_name.strip(), args.source_url.strip(), today)
        except ValueError as exc:
            invalid.append({"index": idx, "reason": str(exc)})
            continue
        key = (ap.norm(lead["company"]), ap.norm(lead["title"]))
        if key in existing:
            duplicates.append({"index": idx, "company": lead["company"], "title": lead["title"], "existing_lead_id": existing[key].get("lead_id", "")})
            continue
        if lead["lead_id"] in seen_ids:
            lead["lead_id"] = lead["lead_id"] + "-" + ap.slug_hash(str(idx) + lead["apply_url"])
        rows.append(lead)
        existing[key] = lead
        seen_ids.add(lead["lead_id"])
        added.append(lead)
    if added:
        ap.write_csv_atomic(pool_path, ap.JOB_COLUMNS, rows)
    summary = {
        "ok": not invalid,
        "input_rows": len(raw_leads),
        "added": len(added),
        "duplicates": len(duplicates),
        "invalid": len(invalid),
        "pool_rows": len(rows),
        "added_lead_ids": [r["lead_id"] for r in added],
        "duplicate_rows": duplicates,
        "invalid_rows": invalid,
        "wrote_pool": bool(added),
    }
    if args.report:
        ap.write_json_atomic(Path(args.report).expanduser().resolve(), summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if not invalid else 1


if __name__ == "__main__":
    raise SystemExit(main())
