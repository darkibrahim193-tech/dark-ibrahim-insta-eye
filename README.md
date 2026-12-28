# DARK IBRAHIM INSTA EYE v5.1.0

**Instagram OSINT & Scraper Suite — Professional Edition**

![INSTA EYE terminal banner](assets/insta-eye-demo.png)

![Version](https://img.shields.io/badge/Version-5.1.0-red) ![Python](https://img.shields.io/badge/Python-3.9%2B-blue) ![License](https://img.shields.io/badge/License-Custom_Proprietary-red) ![Tests](https://img.shields.io/badge/Tests-697_Passing-brightgreen) ![Platforms](https://img.shields.io/badge/Termux_%7C_NetHunter_%7C_Kali_%7C_Arch-Terminal-cyan)

```
Developer : DARK IBRAHIM
Title     : Cyber Security Expert & Bug Hunter
GitHub    : https://github.com/darkibrahim193-tech
Telegram  : @Hunter_1B4H14
Website   : https://darkibrahim193-tech.github.io/
Version   : 5.1.0
License   : Free Personal Use, Source-Available Proprietary
```

## What is INSTA EYE?

**DARK IBRAHIM INSTA EYE** is a professional terminal-based Instagram OSINT
and analysis suite. It fetches public profile data, downloads profile
pictures, posts, reels, stories and highlights, analyzes contact details the account owner publicly listed in the
bio, external link and captions, with confidence indicators, lists followers/following, tracks
profile changes with local snapshots, compares accounts and follow lists,
and generates TXT, JSON, CSV and HTML reports — all through a clean,
color-coded dashboard with the signature `DARK IBRAHIM@InstaEye` prompt.

## Modules

| No. | Module | Category |
| --- | --- | --- |
| 1 | Profile Info Scraper | Profile Analysis |
| 2 | Download Profile Picture (HD) | Media Downloader |
| 3 | Download Posts / Reels | Media Downloader |
| 4 | Download Stories | Media Downloader |
| 5 | Public Contact Analyzer | Contact & Follow Lists |
| 6 | Followers / Following List | Contact & Follow Lists |
| 7 | Login to Instagram | Session |
| 8 | Advanced Profile Intelligence | Intelligence |
| 9 | Followers / Following Intelligence | Intelligence |
| 10 | Report History & Search | Reports & Analysis |
| 11 | Username Intelligence | Reports & Analysis |
| 12 | Public Information Analysis | Reports & Analysis |
| 13 | Configuration Manager | Settings |
| 14 | About & Developer | Settings |
| 99 | Exit Tool | Settings |

## Highlights

- **Advanced Profile Intelligence** — profile and biography analysis,
  public link intelligence (normalization, duplicates, rule-based
  categories), metadata completeness, hashtags, mentions, profile
  image metadata, account comparison with exact/similar verdicts
  (a clearly labelled partial comparison when one profile cannot be
  loaded), and change tracking with timestamped local snapshots,
  a completeness trend, and list-before-clear snapshot history.
- **Followers / Following List** — pre-flight summary with the
  profile's reported counts, validated per-list cap with a
  large-cap warning, measurable progress, local checkpoint/resume
  after interruption (older checkpoints are flagged first),
  partial-result labelling, collision-safe TXT/JSON/CSV export
  sets that always carry the complete list, and a clear
  local-retention reminder.
- **Followers / Following Intelligence** — mutual followers,
  non-followers and fans from your own TXT/CSV/JSON list files,
  with a row-count preview (unique, duplicates, invalid rows by
  reason) before comparing, collision-safe TXT/JSON/CSV exports
  and an optional duplicate-usernames export.
- **Professional Reporting** — structured TXT, JSON, CSV and HTML
  reports (target, source, unavailable fields, warnings and
  limitations in every format) with searchable, filterable local
  report history and duplicate detection.
- **Username Intelligence** — format validation with reasons, similar
  username detection from your own datasets with a dataset preview
  (rows, unique, duplicates, invalid rows) and an adjustable
  minimum-similarity threshold (0.00-1.00 or percent, standard
  0.50) with the exact match total behind the top 20, and
  username comparison using the same similarity definition. Fully local; similarity is a text
  observation only.
- **Public Information Analysis** — full public-text analysis of a
  public profile (bio + external link, with metadata completeness and
  partial labelling for restricted fields) or pasted public text
  (honest `pasted public text` source/target, input line/character
  accounting, truncation labelling). Public links with categories,
  duplicates and malformed entries, contacts with confidence and
  source, hashtags and mentions. Module guide: [5] publicly listed
  contacts + links from a profile, [8] profile
  analyze/compare/snapshots, [12] full public-text analysis.
- **Smart Error Management** — clear explanations for rate limits,
  connection problems, expired sessions and security checkpoints.
- **Configuration Manager** — report directory, follower cap, posts
  limit, log level and snapshot retention in one `config.json`, with
  resolved folder locations, environment-override indicators, an
  optional copy when a folder changes (originals untouched), and a
  confirmed reset to defaults.
- **Secure Sessions** — hidden password entry, atomic owner-only
  session saving, live session status with saved-session age on the
  dashboard, guided official-app checkpoint steps, expired-session
  re-login, rate-limit-safe login flow, and verified logout that
  removes the session file.
- **Hardened Downloads** — HTTPS-only image downloads with content
  validation, size caps, atomic writes and automatic retry on
  transient network errors.
- **Automated test suite** — synthetic data and mocks only, covering
  validation, extraction, reporting, snapshots, sessions, downloads
  and the menu dispatch.

## Compatibility

INSTA EYE is a pure-Python terminal application for ARM64 and x86_64.
Verified by the automated suite on Linux x86_64 with Python 3.12;
the same codebase targets these terminal environments:

- Termux (Android)
- Kali NetHunter Rootless (Android)
- Kali Linux
- Arch Linux
- Debian / Ubuntu
- Any standard Linux terminal

Python 3.9 or newer. See [INSTALL.md](INSTALL.md) for step-by-step setup
on each platform.

## Installation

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

Verify the installation, then start the tool:

```
python3 main.py --diagnostics
```

Full per-platform instructions: [INSTALL.md](INSTALL.md).

## Usage

```
python3 main.py
```

Pick a module number from the menu and follow the prompts. Press `99`
or `Ctrl+C` to exit cleanly. Full module guide: [USAGE.md](USAGE.md).

Username prompts accept a plain username, an `@username`, or a
pasted profile URL such as `https://www.instagram.com/<username>/`.

Quick checks without opening the menu:

```
python3 main.py --version
```

```
python3 main.py --diagnostics
```

```
python3 main.py --help
```

### Login

Modules [4] Stories and [6] Followers/Following use an Instagram login.
Use option **[7] Login to Instagram** — your password is typed hidden and
is never stored; only a protected session file is saved so you do not
have to log in every time. The dashboard shows whether you are logged
in, have a saved session waiting to load, or are logged out, with the
saved session's age. Logging out removes the session file.

### Output

Everything is saved under the configured report directory (default
`output/`), organized per username:

```
output/<username>/
├── <username>_info.txt     # profile details
├── profile_pic.<ext>        # HD profile picture, extension matches the real format
│                            # (or the URL filename with keep_original_filename)
├── public_contacts.txt/.json/.csv  # publicly listed contacts
│                            # (legacy emails_phones.txt stays readable)
├── followers.txt / .json / .csv  # numbered set if a name exists
├── following.txt / .json / .csv
├── followers.checkpoint.json     # only while a list is partial
├── following.checkpoint.json
├── mutual.txt / non_followers.txt / fans.txt
├── posts/                   # downloaded posts & reels
├── stories/                 # downloaded active stories
├── highlights/              # downloaded highlights
├── snapshots/               # timestamped profile snapshots
└── reports/                 # TXT / JSON / CSV / HTML reports
```

## Requirements

- Python 3.9+
- `instaloader` and `requests` (required)
- `rich` and `pyfiglet` (optional presentation packages; without
  them the tool runs with the plain-text interface)

See `requirements.txt` for the supported version ranges.

## Privacy and ethical use

INSTA EYE works with publicly available information and with accounts
you own or are authorized to access. Some fields require your own
login; restricted fields report their status while the remaining
public fields still load. Public links are analyzed as text and are
never visited. There is no telemetry and no hidden data collection:
reports, snapshots and downloads stay on your device.

## Scope

- Public profile information, public media downloads, and analysis
  of contact details the account owner publicly listed.
- Followers/following features use your own logged-in session.
- Results distinguish available, empty, restricted and unavailable
  fields, with source and collection time.

## Documentation

- [INSTALL.md](INSTALL.md) — installation for every platform
- [USAGE.md](USAGE.md) — module-by-module guide
- [CLI_REFERENCE.md](CLI_REFERENCE.md) — command-line options and exit codes
- [TROUBLESHOOTING.md](TROUBLESHOOTING.md) — common problems and fixes
- [SECURITY.md](SECURITY.md) — security reporting and session safety
- [ARCHITECTURE.md](ARCHITECTURE.md) — module map and data flow
- [DEVELOPMENT.md](DEVELOPMENT.md) — development setup and tests
- [CHANGELOG.md](CHANGELOG.md) — version history
- [CONTRIBUTING.md](CONTRIBUTING.md) — contribution guide

## License and disclaimer

© 2024-2026 DARK IBRAHIM. All rights reserved.

INSTA EYE is free for everyone for personal, non-commercial use under the
**INSTA EYE — Free Personal Use, Source-Available Proprietary License**
(see [LICENSE](LICENSE)). It is not MIT, Apache-2.0, GPL, BSD or any other
open-source license.

Commercial use, redistribution, republishing, distributing modified
versions, and rebranding or claiming the source code as your own are
prohibited without prior written permission from DARK IBRAHIM. Copyright
and attribution notices must not be removed, replaced or falsified.
Third-party dependencies keep their own licenses (see
[THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md)).

Ownership protection, the same system as SafePhone BD:
`COPYRIGHT-MANIFEST.json` records the SHA-256 fingerprint of every
first-party file, generated reports carry the
`© DARK IBRAHIM — All Rights Reserved.` watermark, and the About
screen (menu 14) shows the live status. A changed or removed covered
file reports `MODIFIED COPY`; an untouched copy reports
`ATTRIBUTION INTACT`. The release signature is made with the owner's
own Ed25519 key; until an official signed release is published the
status honestly reads `RELEASE SIGNATURE NOT VERIFIED`. Verify a copy
yourself:

```
python3 -m insta_eye.ownership
```

Authorized use only: gather data from public profiles, or from accounts
you own or are authorized to access, for lawful research. DARK IBRAHIM
is not responsible for any misuse.

## About & Developer

![DARK IBRAHIM](assets/dark-ibrahim-copyright-logo.png)

**DARK IBRAHIM** — Cyber Security Researcher & Tools Developer

**WE DEFEND, NOT DESTROY.**

Menu `[14] About & Developer` inside the tool shows the same
verified links and can open each one in your browser.

### GitHub Accounts

- DARK IBRAHIM — https://github.com/darkibrahim193-tech
- IBRAHIM WEB STUDIO — https://github.com/ibrahim-web-studio

### Official Websites

- DARK IBRAHIM — https://darkibrahim193-tech.github.io/
- IBRAHIM WEB STUDIO — https://ibrahim-web-studio.github.io/

### Social Links

- Facebook (personal profile) —
  https://www.facebook.com/profile.php?id=61597188071401
- Telegram (personal user account) — https://t.me/Hunter_1B4H14
- Telegram Channel — https://t.me/Darkhunterhex
- Telegram Group — https://t.me/DarkSovereign1
- Instagram (personal profile) — https://www.instagram.com/darkibrahim20/
- TikTok — https://www.tiktok.com/@bughunter82

Made by **DARK IBRAHIM** - Cyber Security Expert & Bug Hunter -
[GitHub](https://github.com/darkibrahim193-tech) - Telegram @Hunter_1B4H14
