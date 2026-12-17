#!/usr/bin/env python3
"""Read-only Feishu/Lark Bitable export for a source the user is authorized to use.

The repository does NOT bundle any Base URL. The user supplies their own Base URL
(or app_token/table_id) and authorizes access. Credentials are read from environment variables:

  JOB_FEISHU_ACCESS_TOKEN                       optional direct bearer token (short-lived preferred)
  or JOB_FEISHU_APP_ID + JOB_FEISHU_APP_SECRET  self-built app credentials (tenant token fetched)
Optional:
  JOB_FEISHU_API_BASE   default https://open.feishu.cn/open-apis
  JOB_FEISHU_ACCOUNT_URL optional; only needed for multi-tenant custom domain, e.g. https://open.feishu.cn

Usage:
  python scripts/feishu_source.py --base-url "https://<TENANT>.feishu.cn/base/<APP_TOKEN>?table=<TABLE_ID>&view=<VIEW_ID>" \
      --out <PRIVATE_WORKSPACE>/sources/my_feed.raw.json

This only fetches records the app/token can already read. It prints no credentials and writes raw
records to a local private file. Normalize those rows into your private job queue with an agent or
scripts/import_leads.py; never commit the raw export.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, "").strip() or default


def parse_base_url(url: str) -> tuple[str, str, str]:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("https", "http"):
        raise ValueError("Base URL must start with https:// (or http:// for a local fixture)")
    if "/base/" not in parsed.path:
        raise ValueError("Base URL must look like https://<TENANT>.feishu.cn/base/<APP_TOKEN>?table=<TABLE_ID>&view=<VIEW_ID>")
    app_token = urllib.parse.unquote(parsed.path.split("/base/", 1)[1].split("/", 1)[0]).strip()
    query = urllib.parse.parse_qs(parsed.query)
    table_id = (query.get("table") or [""])[0].strip()
    view_id = (query.get("view") or [""])[0].strip()
    if not app_token or not table_id:
        raise ValueError("Base URL must contain /base/<APP_TOKEN> and ?table=<TABLE_ID>")
    return app_token, table_id, view_id


def request_json(url: str, method: str = "GET", headers: dict | None = None, payload: dict | None = None, timeout: float = 30):
    data = None
    hdrs = {"Accept": "application/json", "User-Agent": "job-apply-autopilot/1.0"}
    hdrs.update(headers or {})
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        hdrs["Content-Type"] = "application/json; charset=utf-8"
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:500]
        raise RuntimeError(f"Feishu HTTP {exc.code}: {detail}") from None
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Feishu network error: {exc.reason}") from None


def get_token(api_base: str) -> str:
    direct = env("JOB_FEISHU_ACCESS_TOKEN")
    if direct:
        return direct
    app_id = env("JOB_FEISHU_APP_ID")
    app_secret = env("JOB_FEISHU_APP_SECRET")
    if not app_id or not app_secret:
        raise SystemExit("Set JOB_FEISHU_ACCESS_TOKEN, or both JOB_FEISHU_APP_ID and JOB_FEISHU_APP_SECRET (process env only).")
    # tenant_access_token internal endpoint (custom apps). Credentials stay in process memory.
    body = request_json(f"{api_base}/auth/v3/tenant_access_token/internal", method="POST", payload={"app_id": app_id, "app_secret": app_secret})
    code = body.get("code", 0)
    if code != 0:
        raise RuntimeError(f"Feishu auth error code={code} msg={body.get('msg', '')}")
    token = body.get("tenant_access_token") or ""
    if not token:
        raise RuntimeError("Feishu auth response missing tenant_access_token")
    return token


def fetch_records(app_token: str, table_id: str, view_id: str = "", limit: int = 0) -> list[dict]:
    api_base = env("JOB_FEISHU_API_BASE", "https://open.feishu.cn/open-apis").rstrip("/")
    token = get_token(api_base)
    headers = {"Authorization": f"Bearer {token}"}
    items: list[dict] = []
    page_token = ""
    seen_tokens: set[str] = set()
    for _ in range(200):  # bounded pagination guard
        query = {"page_size": "500"}
        if view_id:
            query["view_id"] = view_id
        if page_token:
            query["page_token"] = page_token
        url = f"{api_base}/bitable/v1/apps/{urllib.parse.quote(app_token, safe='')}/tables/{urllib.parse.quote(table_id, safe='')}/records?{urllib.parse.urlencode(query)}"
        body = request_json(url, method="GET", headers=headers)
        code = body.get("code", 0)
        if code != 0:
            raise RuntimeError(f"Feishu bitable error code={code} msg={body.get('msg', '')}. Check app/token scopes, table access and whether the app is a collaborator of this Base.")
        data = body.get("data") or {}
        page_items = data.get("items") or []
        for item in page_items:
            items.append({"record_id": item.get("record_id", ""), "fields": item.get("fields") or {}})
            if limit and len(items) >= limit:
                return items
        if not data.get("has_more"):
            break
        page_token = str(data.get("page_token") or "")
        if not page_token or page_token in seen_tokens:
            raise RuntimeError("Feishu pagination anomaly: has_more without a new page_token")
        seen_tokens.add(page_token)
        time.sleep(0.25)
    return items


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Read-only Feishu/Lark Bitable export for a user-provided source.")
    ap.add_argument("--base-url", default="", help="The user's own Base URL (kept only in process memory, never written)")
    ap.add_argument("--app-token", default="")
    ap.add_argument("--table-id", default="")
    ap.add_argument("--view-id", default="", help="Optional view filter")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--out", required=True, help="Private local JSON output path")
    args = ap.parse_args(argv)

    app_token = args.app_token.strip()
    table_id = args.table_id.strip()
    view_id = args.view_id.strip()
    if args.base_url:
        p_app, p_table, p_view = parse_base_url(args.base_url)
        app_token = app_token or p_app
        table_id = table_id or p_table
        view_id = view_id or p_view
    if not app_token or not table_id:
        raise SystemExit("Provide --base-url, or both --app-token and --table-id.")
    if args.limit < 0:
        raise SystemExit("--limit must be >= 0")
    try:
        items = fetch_records(app_token, table_id, view_id, args.limit)
    except RuntimeError as exc:
        raise SystemExit(str(exc))
    out = Path(args.out).expanduser().resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": 1,
        "fetched_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "table_id": table_id,
        "view_id": view_id,
        "count": len(items),
        "items": items,
    }
    fd, tmp = tempfile.mkstemp(prefix=out.name + ".", suffix=".tmp", dir=str(out.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        os.replace(tmp, out)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    print(json.dumps({"ok": True, "records": len(items), "saved_to": str(out), "reminder": "Raw source export may contain personal data; keep it private and never commit it."}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
