# Contributing — DARK IBRAHIM INSTA EYE

© DARK IBRAHIM — All Rights Reserved.

Thank you for helping improve INSTA EYE by **DARK IBRAHIM**
(https://github.com/darkibrahim193-tech, Telegram @Hunter_1B4H14).

## Ground rules

- Authorized use only: public profiles, or accounts you own or are
  authorized to access.
- Keep the tool English-only in code, menu and output.
- Keep branding intact: DARK IBRAHIM name, GitHub and Telegram
  (@Hunter_1B4H14) in the banner and docs.
- Pure-Python, portable code: it must run on Termux, Kali NetHunter,
  Kali Linux, Arch Linux, Debian/Ubuntu and generic Linux terminals.
  No distro-specific paths or shell commands in code.
- No hardcoded credentials, tokens or API keys — ever.
- Every menu option must work; no placeholder functions.

## Development setup

```
git clone https://github.com/darkibrahim193-tech/dark-ibrahim-insta-eye.git
```

```
cd dark-ibrahim-insta-eye
```

```
python3 -m venv .venv && source .venv/bin/activate
```

```
python3 -m pip install -r requirements.txt
```

## Project layout

```
main.py            thin entry point
insta_eye/         application package
  app.py           menu dispatch and module handlers
  analysis.py      public link intelligence and comparison verdicts
  config.py        configuration manager
  dependencies.py  interpreter-aware dependency diagnostics
  validation.py    username validation and safe paths
  session.py       login and session file safety
  errors.py        error mapping and logging
  extract.py       public contact/link extraction
  profile.py       profile analysis and image metadata
  compare.py       followers/following intelligence
  username_intel.py username similarity and comparison
  snapshots.py     profile snapshots and diffs
  reports.py       TXT/JSON/CSV/HTML reporting
  storage.py       atomic writes
  ui.py            terminal dashboard
tests/             unittest suite (synthetic data and mocks)
```

## Tests

Run the full suite before submitting changes:

```
python3 -m unittest discover -s tests -v
```

Add tests for new behavior. Tests use synthetic data and mocks only —
no real accounts and no network calls.

## Style

- Type hints and docstrings on public functions.
- Validate all user input; confine all output paths.
- Escape profile/user text before printing it in the terminal.
- Map errors to clear messages; log operational details without
  secrets.
- Lint and type-check before submitting (developer-only tools):

```
python3 -m pip install ruff mypy
```

```
ruff check insta_eye main.py tests
```

```
mypy insta_eye main.py
```

## Workflow

- Work on a branch and keep each change focused and reviewable.
- Run the full test suite and the lint/type checks above.
- Update documentation in the same change when behaviour changes;
  verify every documented command against the real CLI.
- Bug reports: include the tool version, platform, diagnostics
  output and reproduction steps with synthetic data. Never include
  passwords, OTP codes, cookies or session files.
- Pull requests: describe what changed, why, and how it was tested.
- Security-sensitive changes (session handling, downloads, input
  validation, redaction) need tests for the failure paths too, and
  must preserve the authorized-use boundaries in
  [SECURITY.md](SECURITY.md). Contributions must not add private
  profile access, credential handling beyond the user's own login,
  or private contact harvesting.

See [DEVELOPMENT.md](DEVELOPMENT.md) for the full development guide
and [ARCHITECTURE.md](ARCHITECTURE.md) for the module map.
