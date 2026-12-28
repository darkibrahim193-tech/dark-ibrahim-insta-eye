# Security Policy — DARK IBRAHIM INSTA EYE

© DARK IBRAHIM — All Rights Reserved.

Developer: **DARK IBRAHIM** — https://github.com/darkibrahim193-tech —
Telegram @Hunter_1B4H14

## Authorized use

INSTA EYE is built for lawful OSINT research on public profiles and on
accounts you own or are authorized to access. Use it only within
Instagram's Terms of Service and the law of your country.

## Session safety

- Your password is typed hidden, used once to log in, and never stored
  or printed.
- Only an Instaloader session file (`session-<username>`) is kept,
  saved atomically with owner-only (`600`) permissions where the
  filesystem supports them; an interrupted save never replaces a
  working session with a partial one, and storage that cannot set
  owner-only permissions is reported plainly.
- Login failure messages never echo raw server error text.
- Logging out (module 7) deletes the session file and verifies the
  in-memory login is cleared.
- The included `.gitignore` keeps session files, local configuration
  and output data out of git.
- Expired or invalid sessions are reported clearly with a stable
  error code, and the login flow continues straight to a fresh login
  with your own account.
- Session status displays show only the account name and how long ago
  the session file was saved; session contents are never displayed
  or logged. A symlink at the session path is never followed.
- Never share your password, OTP, 2FA code or session file with
  anyone. If Instagram shows a security checkpoint, approve
  "This was me" in the official app on your own connection.

## Data handling

- Reports, snapshots and downloads are saved locally under the
  configured report directory, organized per username.
- Usernames are validated before use, and every output path is
  confined inside the report directory.
- Logs contain operational messages only — never passwords, cookies or
  session secrets.
- Extracted contacts are publicly listed information and carry a
  confidence indicator with the reason for the match.
- Profile picture downloads are HTTPS-only on port 443, size-capped,
  and the downloaded bytes are validated as a real image before
  saving. The picture host is resolved and checked immediately
  before every request, including each redirect: every resolved
  address must be a public address, redirects are re-validated, and
  TLS certificate verification stays on. Files are written
  atomically, so an interrupted download never replaces a good file
  with a partial one.
- Exported CSV reports neutralize spreadsheet formula injection.
- Rate limits are respected: a 429 response is reported with
  guidance to wait, never retried automatically or evaded.

## Reporting a security issue

Please report security issues privately, either through GitHub
Security Advisories on the repository
(https://github.com/darkibrahim193-tech/dark-ibrahim-insta-eye) or to
DARK IBRAHIM on Telegram: @Hunter_1B4H14.

Include the tool version (`python3 main.py --version`), your
platform (for example Kali NetHunter, Termux, Arch Linux), the
diagnostics output (`python3 main.py --diagnostics`) and steps to
reproduce with synthetic data.

### Scope

Reports about the tool itself are in scope: session handling, local
file safety, input validation, download verification, error and log
redaction, and dependency safety.

### Never disclose publicly

- Passwords, OTP or 2FA codes, cookies, or session file contents —
  yours or anyone else's. A report never needs real credentials;
  synthetic examples reproduce security issues safely.
- Private personal information of third parties.

### Disclosure expectations

Please allow the maintainer a reasonable opportunity to investigate
and fix a confirmed issue before publishing details. Coordinated
disclosure keeps users of the tool safe.

## Privacy boundaries

- INSTA EYE processes publicly available information, or information
  from accounts you own or are authorized to access.
- Module 5, the Public Contact Analyzer, processes contact details
  the account owner explicitly listed in public text, labelled with
  their source.
- Public links are analyzed as text and are never visited.
- No telemetry, no hidden data collection, no external reporting:
  reports, snapshots and downloads stay on your device.
