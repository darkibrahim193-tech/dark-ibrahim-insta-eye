# DARK IBRAHIM INSTA EYE v5.0.0

![DARK IBRAHIM Logo](logo.jpg)

**Instagram OSINT & Scraper Suite — Professional Edition**

![Version](https://img.shields.io/badge/Version-5.0.0-red) ![Python](https://img.shields.io/badge/Python-3.9%2B-blue) ![License](https://img.shields.io/badge/License-MIT-green) ![Kali Linux Tested](https://img.shields.io/badge/Kali_Linux-Tested_%E2%9C%93_Verified-brightgreen) ![Tests](https://img.shields.io/badge/Tests-61_Passing-brightgreen) ![Platforms](https://img.shields.io/badge/Termux_%7C_NetHunter_%7C_Kali_%7C_Arch-Supported-cyan)

```
Developer : DARK IBRAHIM
Title     : Cyber Security Expert & Bug Hunter
GitHub    : https://github.com/darkibrahim193-tech
Telegram  : @Hunter_1B4H14
Version   : 5.0.0
License   : MIT
```

## What is INSTA EYE?

**DARK IBRAHIM INSTA EYE** is a professional terminal-based Instagram OSINT
and analysis suite. It fetches public profile data, downloads profile
pictures, posts, reels and stories, extracts publicly listed emails and
phone numbers with confidence indicators, lists followers/following, tracks
profile changes with local snapshots, compares accounts and follow lists,
and generates TXT, JSON, CSV and HTML reports — all through a clean,
color-coded dashboard with the signature `DARK IBRAHIM@InstaEye` prompt.

## Modules

| No. | Module | Category |
| --- | --- | --- |
| 1 | Profile Info Scraper | OSINT |
| 2 | Download Profile Picture (HD) | Downloader |
| 3 | Download Posts / Reels | Downloader |
| 4 | Download Stories | Downloader |
| 5 | Email / Phone Extractor | OSINT |
| 6 | Followers / Following List | OSINT |
| 7 | Login to Instagram | Session |
| 8 | Advanced Profile Intelligence | Intelligence |
| 9 | Followers / Following Intelligence | Intelligence |
| 10 | Report History & Search | Reports |
| 11 | Username Intelligence | Intelligence |
| 12 | Public Information Analysis | OSINT |
| 13 | Configuration Manager | System |
| 99 | Exit Tool | System |

## Highlights

- **Advanced Profile Intelligence** — profile and biography analysis,
  public links, hashtags, mentions, profile image metadata, account
  comparison, and change tracking with timestamped local snapshots.
- **Followers / Following Intelligence** — mutual followers,
  non-followers, fans, duplicate detection, TXT/JSON/CSV export.
- **Professional Reporting** — timestamped TXT, JSON, CSV and HTML
  reports with searchable report history.
- **Username Intelligence** — format validation with reasons, similar
  username detection from your own datasets, username comparison.
- **Public Information Analysis** — public links and contact detection
  with confidence indicators.
- **Smart Error Management** — clear explanations for rate limits,
  connection problems, expired sessions and security checkpoints.
- **Configuration Manager** — report directory, follower cap, posts
  limit, log level and snapshot retention in one `config.json`.
- **Secure Sessions** — hidden password entry, owner-only session file
  permissions, clean logout that removes the session file.

## Compatibility

INSTA EYE runs on every major terminal environment, ARM64 and x86_64:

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
pip install -r requirements.txt
```

## Usage

```
python3 main.py
```

Pick a module number from the menu and follow the prompts. Press `99`
or `Ctrl+C` to exit cleanly. Full module guide: [USAGE.md](USAGE.md).

### Login

Modules [4] Stories and [6] Followers/Following use an Instagram login.
Use option **[7] Login to Instagram** — your password is typed hidden and
is never stored; only a protected session file is saved so you do not
have to log in every time. Logging out removes the session file.

### Output

Everything is saved under the configured report directory (default
`output/`), organized per username:

```
output/<username>/
├── <username>_info.txt     # profile details
├── profile_pic.jpg          # HD profile picture
├── emails_phones.txt        # publicly listed contacts
├── followers.txt / .json / .csv
├── following.txt / .json / .csv
├── mutual.txt / non_followers.txt / fans.txt
├── posts/                   # downloaded posts & reels
├── stories/                 # downloaded stories
├── snapshots/               # timestamped profile snapshots
└── reports/                 # TXT / JSON / CSV / HTML reports
```

## Requirements

- Python 3.9+
- `instaloader`, `requests`, `rich`, `pyfiglet` (see `requirements.txt`)

## Documentation

- [INSTALL.md](INSTALL.md) — installation for every platform
- [USAGE.md](USAGE.md) — module-by-module guide
- [SECURITY.md](SECURITY.md) — session safety and authorized use
- [CHANGELOG.md](CHANGELOG.md) — version history
- [CONTRIBUTING.md](CONTRIBUTING.md) — contribution guide

## License and disclaimer

This project is licensed under the MIT License.

Authorized use only: gather data from public profiles, or from accounts
you own or are authorized to access, for lawful research. DARK IBRAHIM
is not responsible for any misuse.

Made by **DARK IBRAHIM** - Cyber Security Expert & Bug Hunter -
[GitHub](https://github.com/darkibrahim193-tech) - Telegram @Hunter_1B4H14
