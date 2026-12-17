# Contributing

Thanks for helping make job-application automation more reliable and more privacy-respecting.

## Good contributions

- A **sanitised** ATS note / adapter template for a site family (domain fingerprint, control type, verified behaviour, failure case, verification date) with all candidate data removed.
- Fixes to `scripts/cdp.mjs`, `scripts/page-probe.js`, `scripts/autopilot.py`, IMAP/SMTP helpers.
- Additional anonymous regression fixtures (local HTML only; no copied live pages with personal data).
- Translations, docs improvements, clearer failure modes.

## Rules

1. **No personal data or secrets** — not in code, tests, fixtures, screenshots, commit messages or branch names. Use `example.test` domains and obvious placeholders.
2. **No live-account tests in CI** — tests run against local fixtures only.
3. **Factual adapters** — write what you actually observed and on what date; mark unverified guesses as `UNKNOWN`. Site selectors change; prefer durable semantic anchors over magic coordinates.
4. **No bypass tooling** — do not add CAPTCHA-solving, anti-bot evasion, credential-stuffing, scraping of private data, or anything that operates an account without its owner's authorisation.
5. **No whole-page screenshots by default** in examples/logs; prefer minimal text/JSON traces and redact any sensitive values.

## Pull request checklist

```bash
python -m unittest discover -s tests -v
python scripts/privacy_scan.py .
node --check scripts/cdp.mjs
```

- [ ] tests pass
- [ ] privacy scan reports no findings
- [ ] no PDF/JPG/DOCX/XLSX or browser profile files
- [ ] docs updated for any changed CLI flag
- [ ] adapter notes contain a `verified_on` date and a `scope`/limitations line
- [ ] commits use a non-personal author address if you want to stay anonymous (e.g. GitHub noreply address)
