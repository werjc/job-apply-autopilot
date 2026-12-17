# Security & Privacy

This is a **privacy-by-design** public skill package. No real candidate data or credentials belong in this repository.

## If you find a leak in this repository

Please **do not** open a public issue containing the leaked value. Use GitHub's private vulnerability reporting / security advisory for this repository and include only the file path, line, and kind of data. If the leak is a live credential, rotate/revoke it at the provider as soon as possible.

## Never submit here

- resumes, cover letters, portfolios, transcripts, certificates, photos or signatures;
- names, phone numbers, personal email addresses, national-ID numbers, addresses, student IDs;
- passwords, OTPs, cookies, session tokens, API keys, SSH keys, e-mail authorization codes;
- private Feishu Base / Bitable URLs, tenant tokens, app secrets, table IDs that are not yours to share;
- browser profiles, HAR files, screenshots with personal data.

## Credential boundary in this toolkit

- `scripts/imap_otp.py` and `scripts/smtp_apply.py` read credentials only from environment variables.
- Do not write OTPs or mailbox contents into logs, reports, adapter notes, or git.
- `.gitignore` blocks common private data and binary document types by default.
- Run `python scripts/privacy_scan.py .` before every public commit.
- The scanner is a safety net, not a proof of anonymity: inspect `git status`, `git log -p`, commit metadata and any binary assets manually as well.
- Use a dedicated browser profile for automation. Do not export cookies into the repository.
- Only operate accounts you own and for which the account holder authorised this automation. Human-verification steps stay with the account holder; never use third-party CAPTCHA-solving or bypass services.
