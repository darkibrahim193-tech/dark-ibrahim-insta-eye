# Changelog — DARK IBRAHIM INSTA EYE

All notable changes to this project are documented here.

## [5.0.0] - 2026-12-12

Professional OSINT upgrade. The v4.0.4 identity, branding, menu style
and all seven original modules are preserved and strengthened.

### Added
- Advanced Profile Intelligence (module 8): profile and biography
  analysis, public links/hashtags/mentions, profile image metadata,
  account comparison, and profile change tracking with timestamped
  local snapshots and diffs.
- Followers / Following Intelligence (module 9): mutual followers,
  non-followers, fans, duplicate detection, TXT/JSON/CSV export from
  fetched or user-provided lists.
- Advanced Reporting: timestamped TXT, JSON, CSV and self-contained
  HTML reports, with searchable report history (module 10).
- Username Intelligence (module 11): format validation with reasons,
  similar username detection from user-provided datasets, username
  comparison with edit distance.
- Public Information Analysis (module 12): public link analysis and
  contact detection with confidence indicators.
- Configuration Manager (module 13): `config.json` for report
  directory, follower cap, posts limit, caption scan limit, log level,
  snapshot retention and session directory.
- Professional terminal dashboard with login status line, categorized
  menu and result summaries.
- Modular package architecture (`insta_eye/`) with type hints and
  docstrings; thin `main.py` entry point.
- Automated test suite (unittest, synthetic data and mocks).
- Documentation: README, INSTALL, USAGE, SECURITY, CONTRIBUTING,
  CHANGELOG and release notes. Install guides cover Kali NetHunter
  Rootless, Termux, Kali Linux, Arch Linux, Debian/Ubuntu and generic
  Linux terminals (ARM64 and x86_64).

### Improved
- Username validation before every request and file path; all output
  paths confined inside the report directory.
- Session files saved with owner-only permissions; logout deletes the
  session file; expired sessions reported clearly; `.gitignore` covers
  session files, config and output.
- Stories module naming and guidance aligned with logged-in viewing.
- Email/phone extraction with strict validation, normalization,
  deduplication and confidence indicators.
- Followers/following fetching with configurable cap, progress,
  deduplication, atomic writes and TXT/JSON/CSV export.
- Profile picture download with streaming, size cap, content-type
  check and image metadata.
- Clear error messages for not found, private accounts, login
  required, forbidden, 429 rate limits, connection and timeout
  problems, bad credentials, 2FA and security checkpoints, plus
  structured logging.
- Terminal markup escaping for all profile and user text.
- Lean, pinned dependencies: `instaloader`, `requests`, `rich`,
  `pyfiglet`. Python 3.9+.

## [4.0.4] - 2026-11-30

- Initial release: profile info, HD profile picture, posts/reels,
  stories, email/phone extractor, followers/following list and login
  in a color-coded terminal menu.
