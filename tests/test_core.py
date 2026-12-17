"""Unit tests for job-apply-autopilot core helpers (stdlib unittest only)."""
from __future__ import annotations

import csv
import email
import io
import json
import os
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from email.message import EmailMessage
from email.utils import format_datetime
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import autopilot as ap  # noqa: E402
import import_leads  # noqa: E402
import privacy_scan  # noqa: E402
import smtp_apply  # noqa: E402
import imap_otp  # noqa: E402
import feishu_source  # noqa: E402


def call_main(mod, argv):
    out = io.StringIO()
    with redirect_stdout(out):
        try:
            rc = mod.main(argv)
        except SystemExit as exc:
            code = exc.code
            rc = int(code) if isinstance(code, int) else (0 if code is None else 1)
    return rc, out.getvalue()


class AutopilotWorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ws = Path(self.tmp.name) / "private-ws"
        rc, out = call_main(ap, ["init", "--dir", str(self.ws)])
        self.assertEqual(rc, 0, out)
        self.assertEqual(json.loads(out)["ok"], True)

    def test_init_layout_bom_crlf_and_refuses_overwrite(self):
        self.assertTrue((self.ws / "workspace.json").is_file())
        for name in ("profile/candidate.json", "profile/answers.json", "profile/policy.json"):
            self.assertTrue((self.ws / name).is_file(), name)
        for name in ("job_pool.csv", "application_log.csv", "follow_up.csv"):
            raw = (self.ws / "data" / name).read_bytes()
            self.assertTrue(raw.startswith(b"\xef\xbb\xbf"), name)
            self.assertIn(b"\r\n", raw)
        rc, _ = call_main(ap, ["init", "--dir", str(self.ws)])
        self.assertNotEqual(rc, 0)
        self.assertTrue((self.ws / ".gitignore").read_text(encoding="utf-8").startswith("#"))

    def test_source_registry_update_list_and_disable(self):
        rc, out = call_main(ap, ["add-source", "--dir", str(self.ws), "--name", "demo feed", "--kind", "feishu_base", "--url", "https://portal.example.test/base/abc?table=tbl1"])
        self.assertEqual(rc, 0, out)
        self.assertEqual(json.loads(out)["action"], "added")
        rc, out = call_main(ap, ["add-source", "--dir", str(self.ws), "--name", "demo feed", "--kind", "feishu_base", "--url", "https://portal.example.test/base/abc?table=tbl1", "--disabled"])
        self.assertEqual(rc, 0, out)
        self.assertEqual(json.loads(out)["action"], "updated")
        rc, out = call_main(ap, ["sources", "--dir", str(self.ws), "--json"])
        sources = json.loads(out)
        self.assertEqual(len(sources), 1)
        self.assertFalse(sources[0]["enabled"])
        rc, _ = call_main(ap, ["add-source", "--dir", str(self.ws), "--name", "bad", "--kind", "manual", "--url", "file:///etc/passwd"])
        self.assertNotEqual(rc, 0)

    def test_import_dedupe_priority_deadline_and_log_idempotency(self):
        leads_file = Path(self.tmp.name) / "leads.json"
        leads_file.write_text(json.dumps({"leads": [
            {"company": "Beta Example", "title": "Packaging Graduate", "priority": "P2", "deadline": "2099-12-31", "apply_url": "https://jobs.example.test/2"},
            {"company": "Alpha Example", "title": "AI Applications Trainee", "priority": "P1", "deadline": "2099-06-30", "apply_url": "https://jobs.example.test/1"},
            {"company": "Old Example", "title": "Expired Role", "priority": "P0", "deadline": "2000-01-01", "apply_url": "https://jobs.example.test/0"},
            {"company": "Alpha Example", "title": "Second Role", "priority": "high", "deadline": "unknown", "apply_url": "https://jobs.example.test/3"},
        ]}, ensure_ascii=False), encoding="utf-8")
        rc, out = call_main(import_leads, ["--dir", str(self.ws), "--file", str(leads_file), "--source-name", "my-feed"])
        self.assertEqual(rc, 0, out)
        summary = json.loads(out)
        self.assertEqual((summary["added"], summary["invalid"], summary["duplicates"]), (4, 0, 0))
        # Re-import skips duplicates and writes nothing.
        rc, out = call_main(import_leads, ["--dir", str(self.ws), "--file", str(leads_file)])
        self.assertEqual(rc, 0, out)
        summary = json.loads(out)
        self.assertEqual((summary["added"], summary["duplicates"]), (0, 4))
        self.assertFalse(summary["wrote_pool"])
        # Expired P0 excluded; P0 "high" comes first, then P1 deadline, then P2.
        rc, out = call_main(ap, ["next", "--dir", str(self.ws), "--today", "2026-01-01", "--json"])
        picked = json.loads(out)
        self.assertEqual([r["title"] for r in picked], ["Second Role", "AI Applications Trainee", "Packaging Graduate"])
        # Invalid lead reports failure but valid rows still import.
        bad = Path(self.tmp.name) / "bad.json"
        bad.write_text(json.dumps([{"company": "Good", "title": "Role"}, {"company": "NoTitle"}]), encoding="utf-8")
        rc, out = call_main(import_leads, ["--dir", str(self.ws), "--file", str(bad)])
        self.assertEqual(rc, 1)
        summary = json.loads(out)
        self.assertEqual((summary["added"], summary["invalid"]), (1, 1))

        evidence = "Confirmation page said Application submitted; reference REF-123"
        rc, out = call_main(ap, ["log", "--dir", str(self.ws), "--company", "Alpha Example", "--title", "AI Applications Trainee", "--status", "submitted", "--evidence", evidence, "--idempotency-key", "alpha-ai-1", "--stage", "Applied", "--attempt-at", "2026-01-02T10:00:00+08:00"])
        self.assertEqual(rc, 0, out)
        rc, out = call_main(ap, ["log", "--dir", str(self.ws), "--company", "Alpha Example", "--title", "AI Applications Trainee", "--status", "submitted", "--evidence", evidence, "--idempotency-key", "alpha-ai-1"])
        self.assertEqual(rc, 0, out)
        self.assertEqual(json.loads(out)["duplicate"], True)
        logs = ap.read_csv(self.ws / "data" / "application_log.csv", ap.LOG_COLUMNS)
        self.assertEqual(len(logs), 1)
        pool = ap.read_csv(self.ws / "data" / "job_pool.csv", ap.JOB_COLUMNS)
        target = next(r for r in pool if r["title"] == "AI Applications Trainee")
        self.assertEqual(target["status"], "submitted")
        self.assertEqual(target["applied_at"], "2026-01-02T10:00:00+08:00")
        self.assertEqual(target["current_stage"], "Applied")
        # Submitted job leaves the queue.
        rc, out = call_main(ap, ["next", "--dir", str(self.ws), "--today", "2026-01-03", "--json"])
        self.assertNotIn("AI Applications Trainee", [r["title"] for r in json.loads(out)])
        # Submitted requires real evidence; missing evidence exits non-zero.
        rc, _ = call_main(ap, ["log", "--dir", str(self.ws), "--company", "X", "--title", "Y", "--status", "submitted", "--evidence", "  "])
        self.assertNotEqual(rc, 0)
        # CSV remains UTF-8 BOM + CRLF after rewrites.
        self.assertTrue((self.ws / "data" / "job_pool.csv").read_bytes().startswith(b"\xef\xbb\xbf"))
        self.assertIn(b"\r\n", (self.ws / "data" / "job_pool.csv").read_bytes())

    def test_import_url_and_deadline_validation(self):
        p = Path(self.tmp.name) / "badfields.json"
        p.write_text(json.dumps([
            {"company": "A", "title": "B", "apply_url": "javascript:alert(1)"},
            {"company": "C", "title": "D", "deadline": "2026-02-31"},
        ]), encoding="utf-8")
        rc, out = call_main(import_leads, ["--dir", str(self.ws), "--file", str(p)])
        self.assertEqual(rc, 1)
        summary = json.loads(out)
        self.assertEqual(summary["added"], 0)
        self.assertEqual(summary["invalid"], 2)


class PrivacyScanTests(unittest.TestCase):
    def test_clean_text_with_examples_only(self):
        text = "Contact demo@example.com or see https://portal.example.test/docs\nJOB_SMTP_HOST=smtp.example.com\npassword = '<your-app-password>'\n"
        self.assertEqual(privacy_scan.scan_text("clean.md", text), [])

    def test_detects_constructed_secret_shapes_without_echoing_values(self):
        email_value = "alice" + "@" + "realcompany.com"
        phone = "13" + "800138000"
        id_value = "110101" + "19900101" + "1234"
        token = "gh" + "p_" + ("AbCd1234" * 4)
        generic = "password = " + '"' + "S3cr3tValue123" + '"'
        winpath = "C:" + chr(92) + "Users" + chr(92) + "alice" + chr(92) + "file.txt"
        text = "\n".join([email_value, phone, id_value, token, generic, winpath])
        findings = privacy_scan.scan_text("leak.txt", text)
        categories = {f["category"] for f in findings}
        for cat in ("email_address", "cn_mobile_number", "cn_id_number_pattern", "github_token", "generic_secret_assignment", "local_user_path"):
            self.assertIn(cat, categories)
        rendered = json.dumps(findings)
        for secret in (email_value, phone, id_value, token, "S3cr3tValue123", "alice"):
            self.assertNotIn(secret, rendered)

    def test_binary_documents_and_clean_tree(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "README.md").write_text("Clean example for demo@example.com", encoding="utf-8")
            findings, scanned = privacy_scan.scan_path(root)
            self.assertEqual((findings, scanned), ([], 1))
            (root / "resume.pdf").write_bytes(b"%PDF-1.4 placeholder")
            findings, _ = privacy_scan.scan_path(root)
            self.assertEqual([f["category"] for f in findings], ["binary_document"])


class SmtpTests(unittest.TestCase):
    def test_preview_only_default_and_no_password_needed(self):
        with tempfile.TemporaryDirectory() as td:
            body = Path(td) / "body.txt"
            body.write_text("Hello Example Team,\nPLACEHOLDER application body.\n", encoding="utf-8")
            attach = Path(td) / "resume.pdf"
            attach.write_bytes(b"%PDF-1.4 placeholder resume for example")
            env = {"JOB_SMTP_HOST": "smtp.example.com", "JOB_SMTP_USER": "sender@example.com"}
            with mock.patch.dict(os.environ, env, clear=False):
                os.environ.pop("JOB_SMTP_PASSWORD", None)
                rc, out = call_main(smtp_apply, ["--to", "jobs@example.com", "--subject", "[PLACEHOLDER] Application", "--body-file", str(body), "--attach", str(attach)])
            self.assertEqual(rc, 0, out)
            payload = json.loads(out)
            self.assertEqual(payload["mode"], "preview_only")
            self.assertEqual(payload["subject"], "[PLACEHOLDER] Application")
            self.assertEqual(payload["attachments"][0]["name"], "resume.pdf")
            self.assertNotIn("PLACEHOLDER application body.", out)
            # Explicit --send without credentials fails before opening any network connection.
            with mock.patch.dict(os.environ, env, clear=False):
                os.environ.pop("JOB_SMTP_PASSWORD", None)
                rc, _ = call_main(smtp_apply, ["--to", "jobs@example.com", "--subject", "x", "--body-file", str(body), "--send"])
            self.assertNotEqual(rc, 0)

    def test_recipient_validation_and_header_injection(self):
        with tempfile.TemporaryDirectory() as td:
            body = Path(td) / "body.txt"
            body.write_text("hello", encoding="utf-8")
            env = {"JOB_SMTP_HOST": "smtp.example.com", "JOB_SMTP_USER": "sender@example.com"}
            with mock.patch.dict(os.environ, env, clear=False):
                rc, _ = call_main(smtp_apply, ["--to", "not-an-email", "--subject", "x", "--body-file", str(body)])
                self.assertNotEqual(rc, 0)
                rc, _ = call_main(smtp_apply, ["--to", "jobs@example.com", "--subject", "ok\r\nBcc: x@example.com", "--body-file", str(body)])
                self.assertNotEqual(rc, 0)
                rc, _ = call_main(smtp_apply, ["--to", "a@example.com,a@example.com", "--subject", "x", "--body-file", str(body)])
                self.assertEqual(rc, 0)


class ImapTests(unittest.TestCase):
    def test_extract_codes_chinese_and_english(self):
        self.assertIn("123456", imap_otp.extract_codes("【Example】登录验证码", "您的登录验证码为 123456，5 分钟内有效。"))
        self.assertIn("654321", imap_otp.extract_codes("Your security code", "Your verification code: 654321. Expires in 10 minutes."))
        self.assertEqual(imap_otp.extract_codes("No codes", "Thanks for applying to Example."), [])

    def _raw(self, sender: str, subject: str, body: str) -> bytes:
        msg = EmailMessage()
        msg["From"] = sender
        msg["To"] = "applicant@example.com"
        msg["Subject"] = subject
        msg["Date"] = format_datetime(datetime.now(timezone.utc))
        msg.set_content(body)
        return msg.as_bytes()

    def test_fetch_is_read_only_peek_filtered_and_bounded(self):
        newest = self._raw("Example Careers <jobs@example.test>", "Verification code", "Your verification code is 765432")
        older = self._raw("Other <news@example.test>", "Newsletter", "Nothing relevant")
        instances = []

        class FakeIMAP:
            def __init__(self, host, port, timeout=None):
                self.host, self.port, self.timeout = host, port, timeout
                self.calls = []
                instances.append(self)
            def login(self, user, password):
                self.calls.append(("login", user))
                return "OK", [b"logged in"]
            def select(self, mailbox, readonly=False):
                self.calls.append(("select", mailbox, readonly))
                return "OK", [b"1"]
            def search(self, charset, query):
                self.calls.append(("search", charset, query))
                return "OK", [b"1 2"]
            def fetch(self, seq, spec):
                self.calls.append(("fetch", seq.decode() if isinstance(seq, bytes) else str(seq), spec))
                raw = newest if seq == b"2" else older
                return "OK", [(b"1 (BODY[] {1}", raw)]
            def logout(self):
                self.calls.append(("logout",))
                return "BYE", [b""]

        env = {"JOB_IMAP_HOST": "imap.example.test", "JOB_IMAP_USER": "applicant@example.com", "JOB_IMAP_PASSWORD": "placeholder-in-memory-only", "JOB_IMAP_SSL": "1"}
        with mock.patch.dict(os.environ, env, clear=False), mock.patch.object(imap_otp.imaplib, "IMAP4_SSL", FakeIMAP):
            result = imap_otp.fetch(sender="jobs@example.test", subject="verification", minutes=10, limit=5)
        self.assertTrue(result["ok"])
        self.assertEqual(result["count"], 1)
        self.assertIn("765432", result["messages"][0]["codes"])
        self.assertEqual(result["messages"][0]["from_address"], "jobs@example.test")
        calls = instances[0].calls
        self.assertIn(("select", "INBOX", True), calls)
        self.assertTrue(all(c[0] != "fetch" or c[2] == "(BODY.PEEK[])" for c in calls))
        self.assertEqual(instances[0].port, 993)
        # Missing credentials fail closed.
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(SystemExit):
                imap_otp.fetch()


class FeishuSourceTests(unittest.TestCase):
    def test_parse_base_url(self):
        app_token, table_id, view_id = feishu_source.parse_base_url("https://demo.feishu.cn/base/AbC123?table=tblXYZ&view=vewDemo")
        self.assertEqual((app_token, table_id, view_id), ("AbC123", "tblXYZ", "vewDemo"))
        with self.assertRaises(ValueError):
            feishu_source.parse_base_url("https://demo.feishu.cn/wiki/not-a-base")
        with self.assertRaises(ValueError):
            feishu_source.parse_base_url("https://demo.feishu.cn/base/AbC123")

    def test_fetch_paginates_with_bearer_and_never_needs_real_token(self):
        pages = [
            {"code": 0, "data": {"has_more": True, "page_token": "next-1", "items": [{"record_id": "rec1", "fields": {"公司": "Example Co"}}]}},
            {"code": 0, "data": {"has_more": False, "page_token": "", "items": [{"record_id": "rec2", "fields": {"公司": "Example Two"}}]}},
        ]
        seen = []

        def fake_request(url, method="GET", headers=None, payload=None, timeout=30):
            seen.append((url, method, headers.get("Authorization", "")))
            return pages.pop(0)

        env = {"JOB_FEISHU_ACCESS_TOKEN": "placeholder-token-for-tests"}
        with mock.patch.dict(os.environ, env, clear=False), mock.patch.object(feishu_source, "request_json", fake_request):
            items = feishu_source.fetch_records("AppTokenExample", "tblExample", "vewExample")
        self.assertEqual([i["record_id"] for i in items], ["rec1", "rec2"])
        self.assertEqual(len(seen), 2)
        self.assertIn("page_size=500", seen[0][0])
        self.assertIn("view_id=vewExample", seen[0][0])
        self.assertIn("page_token=next-1", seen[1][0])
        self.assertTrue(all(h == "Bearer placeholder-token-for-tests" for _, _, h in seen))


if __name__ == "__main__":
    unittest.main(verbosity=2)
