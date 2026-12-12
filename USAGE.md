# Usage Guide — DARK IBRAHIM INSTA EYE v5.0.0

Start the tool:

```
python3 main.py
```

The dashboard shows the DARK IBRAHIM banner, your login status and the
categorized menu. Enter a module number, follow the prompts, and press
Enter to return to the menu. `99` exits.

## Modules

### [1] Profile Info Scraper
Enter a public username. INSTA EYE shows full name, user ID, bio,
external URL, follower/following/post counts, privacy, verification and
business status, saves `<username>_info.txt`, and stores a timestamped
snapshot for change tracking (module 8).

### [2] Download Profile Picture (HD)
Downloads the public profile picture to
`output/<username>/profile_pic.jpg` and reports size, format and
dimensions.

### [3] Download Posts / Reels
Downloads the latest public posts and reels (you choose how many, up
to 50) into `output/<username>/posts/`.

### [4] Download Stories
Downloads active stories of an account your logged-in account can view,
into `output/<username>/stories/`. Log in first with module 7.

### [5] Email / Phone Extractor
Scans the public bio and recent captions for publicly listed emails and
phone numbers. Every result shows a confidence level (high/medium) and
the reason, and is saved to `emails_phones.txt`.

### [6] Followers / Following List
Fetches followers, following, or both (login required), with a
configurable cap and progress display. Lists are deduplicated and
exported as TXT, JSON and CSV.

### [7] Login to Instagram
Log in with your own account. The password is typed hidden and never
stored; a protected session file keeps you logged in between runs.
Choosing logout deletes the session file. Accounts with 2FA are
supported with the code from your authenticator app or SMS.

### [8] Advanced Profile Intelligence
- **Analyze profile** — account type, follower/following ratio, bio
  analysis (links, contacts, hashtags, mentions), snapshot saving, and
  TXT/JSON/HTML reports.
- **Compare two profiles** — side-by-side fields with numeric deltas,
  exported as TXT/JSON/CSV/HTML.
- **Snapshot changes** — diff between the two latest saved snapshots:
  follower growth, bio changes, privacy changes and more.

### [9] Followers / Following Intelligence
Give two list files (TXT one username per line, CSV, or JSON — for
example the exports from module 6). INSTA EYE reports mutual followers,
non-followers (accounts that don't follow back), fans, and duplicate
entries, and exports each list as TXT/JSON/CSV plus full reports.

### [10] Report History & Search
List all generated reports, newest first, or search report filenames
and contents by keyword.

### [11] Username Intelligence
- **Validate username** — format check with clear reasons.
- **Similar usernames from dataset** — rank usernames from a file you
  provide by similarity to a target username.
- **Compare two usernames** — edit distance, similarity score, common
  prefix and suffix.

### [12] Public Information Analysis
Analyze a public profile's bio and external link, or paste public text
directly. Reports public links (with domains), contacts with
confidence, hashtags and mentions in TXT/JSON/CSV/HTML.

### [13] Configuration Manager
View and change settings saved in `config.json`:

| Setting | Default | Meaning |
| --- | --- | --- |
| `report_dir` | `output` | Where reports and downloads are saved |
| `follower_cap` | `1000` | Max entries per followers/following fetch |
| `posts_limit` | `5` | Default posts/reels download count |
| `captions_scan_limit` | `10` | Captions scanned by module 5 |
| `log_level` | `WARNING` | DEBUG / INFO / WARNING / ERROR |
| `snapshot_retention` | `20` | Snapshots kept per username |
| `session_dir` | `.` | Where the session file is stored |

### [99] Exit Tool
Clean exit.

## Tips

- Instagram rate-limits requests. If you see a 429 message, wait a
  while before trying again.
- If Instagram sends a security checkpoint, open the Instagram app on
  the same connection and approve "This was me", then retry. Never
  share your password or OTP with anyone.
- Private accounts are accessible when your logged-in account follows
  them.

---

Developer: **DARK IBRAHIM** — https://github.com/darkibrahim193-tech —
Telegram @Hunter_1B4H14
