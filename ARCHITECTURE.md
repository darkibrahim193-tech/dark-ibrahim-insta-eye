# Architecture — DARK IBRAHIM INSTA EYE v5.1.0

INSTA EYE is a pure-Python terminal application. The interface layer
presents and prompts; service modules collect, analyze and store;
shared utilities validate, classify errors and write files safely.

## Entry points

| File | Responsibility |
| --- | --- |
| `main.py` | Thin script entry point |
| `insta_eye/__main__.py` | `python3 -m insta_eye` entry point |
| `insta_eye/__init__.py` | Version, author and project constants |
| `insta_eye/app.py` | CLI parsing, dashboard loop, menu dispatch (1–13, 99) and module handlers |

## Modules

| Module | Responsibility |
| --- | --- |
| `insta_eye/ui.py` | Design system: dashboard, categorized menu, status lines, prompts, result tables, plain-text fallback, narrow-terminal rendering |
| `insta_eye/profile.py` | Public profile data model, per-field availability, profile analysis, verified image download and image metadata |
| `insta_eye/extract.py` | Public contact and link extraction from bio, external link and caption text, with confidence and source labels |
| `insta_eye/analysis.py` | Public link intelligence (normalization, categories, duplicates), metadata completeness, consistency observations, text comparison verdicts |
| `insta_eye/compare.py` | Followers/following list intelligence (mutuals, non-followers, fans, duplicates), module 6 checkpoint/resume state and collision-safe list exports |
| `insta_eye/username_intel.py` | Username format validation, similarity ranking and comparison |
| `insta_eye/snapshots.py` | Timestamped local profile snapshots and change classification |
| `insta_eye/reports.py` | Structured TXT, JSON, CSV and HTML reports; local report history, search and filtering |
| `insta_eye/session.py` | Own-account login, protected session file, logout cleanup |
| `insta_eye/config.py` | Settings schema, safe defaults, `config.json` and environment precedence |
| `insta_eye/errors.py` | Error classification with stable codes, safe messages, log and credential redaction |
| `insta_eye/validation.py` | Username and profile-URL parsing, safe filenames, confined output paths |
| `insta_eye/storage.py` | Atomic writes, restrictive permissions, integrity helpers |
| `insta_eye/dependencies.py` | Interpreter-aware dependency and environment diagnostics |

## Data flow

1. `app.py` validates the menu choice and prompts through `ui.py`.
2. Username input is normalized by `validation.py` (plain username,
   `@username`, or profile URL) before any request or file operation.
3. Public profile data is collected through Instaloader; every field
   is read independently, so one restricted field reports its status
   while the remaining public fields still load.
4. Analysis modules (`extract.py`, `analysis.py`, `compare.py`,
   `username_intel.py`) work deterministically on public or
   user-supplied data. Links are analyzed as text and never visited.
5. Downloads stream to a temporary file, are verified (format, size,
   SHA-256), and are atomically moved into place; existing files are
   never overwritten.
6. Reports, snapshots and downloads are written under the configured
   report directory, organized per username, with paths confined
   inside it.

## Storage

- `config.json` — user settings (safe defaults when absent).
- `session-<username>` — own-account session, owner-only permissions
  where the filesystem supports them; logout deletes it.
- `output/` (configurable) — reports, downloads and snapshots.
- No telemetry, no hidden history, no external reporting. Analysis
  of local data works offline.

## Tests

`tests/` holds the unittest suite. Every test uses synthetic data
and mocks — no real accounts and no network calls. See
[DEVELOPMENT.md](DEVELOPMENT.md) for how to run them.

---

Developer: **DARK IBRAHIM** — https://github.com/darkibrahim193-tech —
Telegram @Hunter_1B4H14
