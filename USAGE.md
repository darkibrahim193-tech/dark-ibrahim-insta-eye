# Usage Guide — DARK IBRAHIM INSTA EYE v5.1.0

Start the tool:

```
python3 main.py
```

The dashboard shows the big straight red DARK EYE banner with a large
symmetrical yellow eye picture below it
(developer credit: DARK IBRAHIM), version, session status
(logged in with the saved session's age, a saved session waiting to
be loaded, or not logged in),
dependency status and the categorized menu (red borders, cyan labels,
yellow numbers - readable on narrow phone terminals). Enter a module
number, follow the prompts, and press Enter to return to the menu.
`99` exits, and a blank answer cancels any prompt. Status lines always
carry a text label (SUCCESS, WARNING, ERROR, LOGIN REQUIRED, NO
RESULTS), never colour alone. Set `NO_COLOR=1` for plain output.

`python3 main.py --help` shows the command-line options and
`python3 main.py --version` prints the version; both exit without
opening the menu.

## Modules

### [1] Profile Info Scraper
Enter a public username, an `@username`, or paste the profile URL
(for example `https://www.instagram.com/<username>/`) — every module
that asks for a username accepts all three forms. INSTA EYE shows
full name, user ID, bio,
external URL, follower/following/post counts, privacy, verification and
business status, and prints a field availability summary (available,
empty, restricted and unavailable counts). At the save prompt, press
Enter for the default `<username>_info.txt`, or enter `json` to save
`<username>_info.json` in the standard report format. An existing info
file is never overwritten — the next save uses a numbered name such as
`<username>_info_1.txt`. A timestamped snapshot is also stored for
change tracking (module 8). Restricted or unavailable fields are
labelled as such and never counted as collected, and the saved TXT
report is terminal-safe: escape sequences in profile text are
neutralized before saving.

### [2] Download Profile Picture (HD)
Downloads the public profile picture into `output/<username>/`
(preferring the HD picture URL when the account publishes one) and
reports the saved path, format, dimensions, size and the verified
SHA-256 hash. The downloaded image structure is verified complete
before it is saved, so a truncated transfer is reported instead of
kept. The file extension always matches the real image
format, an existing file is never overwritten (a numbered name is
used instead), and an identical picture already on disk is reported
as a duplicate. By default the file is saved as `profile_pic.<ext>`;
set `keep_original_filename` to `true` in module 13 to keep the
picture URL filename instead (sanitized, with the extension still
corrected to the real format).

### [3] Download Posts / Reels
Downloads the latest public posts and reels (you choose how many, up
to 50) into `output/<username>/posts/`. A pre-flight summary shows
the requested count, destination, login state and account access
before anything downloads; press Enter to start or `n` to cancel.
Progress counts posts (for example `Post 2/5`) with elapsed time.
Posts whose media files are already in the destination and pass
the structure and SHA-256 integrity check are skipped instead of
downloaded again, so an interrupted run can simply be repeated;
a carousel with only some items present downloads the missing
items. A post is reported downloaded only when its verified
media files are complete — caption text files are saved alongside
the media and are not counted as verified media. If some posts
fail, the summary lists their shortcodes and offers one retry of
the failed posts only; rate-limit and login-required responses
stop the run immediately with guidance to wait or log in.

### [4] Download Stories
Downloads stories and highlights of an account your logged-in account
can view. Choose the scope first: `[1]` active stories (blank =
active), `[2]` highlights, or `[3]` both. Active stories save into
`output/<username>/stories/` and highlights into
`output/<username>/highlights/`. A pre-flight summary shows the
account, scope, destination, login state, account access and the
100-item safety cap before anything downloads; press Enter to start
or `n` to cancel. Progress counts items (for example `Story item
2/5`, or `so far` when the total is not reported) with elapsed time.
Items whose media files are already in the destination and pass the
structure and SHA-256 integrity check are skipped instead of
downloaded again, so an interrupted run can simply be repeated.
Each item is matched to its own verified file, so items that share
a filename are each downloaded and counted separately, and an item
listed twice is skipped as a duplicate. The summary separates
downloaded, skipped and failed items with the verified file count
and size. If one section's list cannot be read, the other section
still runs and the failure is listed in the summary. No active stories, login required, an expired session, a
restricted account, a rate limit and a security checkpoint each
report their own clear outcome with an error code and next step.
Log in first with module 7. Highlights cover the highlight reels the
logged-in account can view; story items your login cannot view are
reported as restricted, never downloaded.

### [5] Public Contact Analyzer
Use [5] for publicly listed contacts + links from a profile. For full
public-text analysis of a profile or pasted text use [12]; for profile
analyze/compare/snapshots use [8].
Analyzes contact details the account owner explicitly listed in public
text: the bio, the external link and recent captions. Every result shows
a confidence level (high/medium), its source (bio, external link or
caption) and the reason. Caption scanning shows measurable progress
(captions checked out of the configured limit, with scanned and
skipped counts and elapsed time); a rate-limit or login response stops
the scan and the result is clearly labelled partial. Results save as
TXT (blank keeps the default), JSON or CSV through the standard report
envelope to `public_contacts.txt` / `.json` / `.csv`, never overwriting
an existing file. Earlier `emails_phones.txt` files are left untouched
and remain readable in module [10] Report History & Search. Only
publicly listed information is processed, and obscured contact text is
reported only as written — it is never guessed or deobfuscated.
Public links found in the same text are normalized, deduplicated and
categorized by transparent domain rules (social, video, messaging,
shortener, code, commerce, link hub, other) with their source shown;
links are never visited. A number the owner listed in a public
WhatsApp link (`wa.me/...`) is reported as a listed contact.
Numbers written with Bengali or other digit scripts are normalized,
two numbers written side by side are both reported whole, and the
same number listed in national form in one place and international
form in another is listed once with every source named. Prices,
date and year ranges, opening hours and dotted addresses are not
reported as phone numbers.

### [6] Followers / Following List
Fetches followers, following, or both using your own logged-in
session and only lists that account is authorized to view. Choose
`[1]` Followers, `[2]` Following or `[3]` Both, then enter a cap
from 1 to 100000 per list (blank uses `follower_cap`); digits
from any phone keyboard are accepted, and an invalid cap is
rejected and asked again, never silently adjusted. A pre-flight
summary shows the account, list, cap, the profile's reported
counts, destination, login state, account access, existing
exports and any checkpoint before fetching starts. Caps above
1000 show a large-cap warning and still require confirmation.

Progress shows collected entries against the cap with elapsed time
and users/min. Usernames are validated and deduplicated; the final
summary reports scanned, exported, duplicate, invalid-skipped
and resumed counts for each list, and names any selected list
that was not fetched. When fewer usernames are collected than
the profile reports, the run and the JSON export say so. Completed
lists export as an aligned TXT, JSON and CSV set carrying the
complete list in every format. Existing exports are never
overwritten: when a base filename is already present, the new set
uses a numbered name such as `followers_1.txt`, `followers_1.json`
and `followers_1.csv`. TXT stays one username per line, CSV keeps
its `username` column, and JSON carries the standard report
envelope with the list in `observations.usernames`, so all three
formats remain readable by module [9]. If an export fails partway,
its partial set is removed and the checkpoint is kept for resume.

If fetching is interrupted or Instagram returns a rate-limit,
login, session, private, forbidden or checkpoint response, the run
stops with a stable error code and the list is labelled partial.
Collection also stops as partial when duplicate or invalid
entries flood the scan far beyond the cap. Collected usernames
are kept in a local, owner-only checkpoint
(`followers.checkpoint.json` or `following.checkpoint.json`) with
the target, list, cap and timestamp. On the next run for the same
account and list, INSTA EYE offers to resume and merge without
duplicates, or start fresh; a checkpoint older than 30 days is
flagged first so you can choose. A completed export clears its
checkpoint. A corrupted, mismatched or symlinked checkpoint is
ignored with a warning and existing exports are left untouched.

Retention: exports and checkpoints stay on this device only. Delete
them when they are no longer needed; you are responsible for lists
you keep.

### [7] Login to Instagram
Log in with your own account. The password is typed hidden and never
stored; a protected session file keeps you logged in between runs.
The dashboard and this module show the real session state: logged in
(with how long ago the session was saved), a saved session that has
not been loaded yet, or not logged in. Session contents are never
displayed. When a saved session exists you can load it (or log in
fresh) or delete it; blank cancels and leaves it untouched. An
expired or invalid saved session is reported with its error code and
the flow continues straight to a fresh password login. A rate limit,
security checkpoint or connection failure while loading a saved
session stops the flow instead, so no extra password attempt is added
against the same limit. Session saving is atomic: an interrupted save
never replaces a working session with a partial one, and if the
storage cannot set owner-only permissions the tool says so plainly.
The load/delete choice and the 2FA code accept digits from any phone
keyboard. If Instagram
sends a security checkpoint, INSTA EYE shows the official-app steps
to complete it; the checkpoint is always completed by you in the
Instagram app. Accounts with 2FA are supported with the code from
your authenticator app or SMS. Choosing logout deletes the session
file and verifies the in-memory login is cleared; logging out with
no session says so clearly.

### [8] Advanced Profile Intelligence
Use [8] for profile analyze/compare/snapshots. For publicly listed
contacts + links from a profile use [5]; for full public-text analysis
of a profile or pasted text use [12].
- **Analyze profile** — account type, follower/following ratio (shown
  only when both counts were really collected), bio analysis (links
  with categories, contacts, hashtags, mentions), metadata
  completeness, observation-only consistency notes, snapshot saving,
  and TXT/JSON/HTML reports. A field that could not be collected is
  shown as unavailable, never as zero or "No".
- **Compare two profiles** — side-by-side fields with numeric deltas
  (second minus first, with percentage when the first count is known)
  and exact/similar/different/missing text verdicts (similarity of
  public fields never proves the accounts share an owner), exported
  as TXT/JSON/CSV/HTML. If one profile cannot be loaded, INSTA EYE
  shows a clearly labelled partial comparison: the available side in
  full, the unavailable side with its error code and next step, and
  no similarity verdict from one side alone. A rate-limit, login,
  session or checkpoint response stops fetching immediately.
- **Snapshot changes** — diff between the two latest readable saved
  snapshots for that username (a corrupted or wrong-username record
  is skipped and counted, never attributed to the account):
  follower growth, bio changes, privacy changes and more. Fields
  that became unavailable are reported separately and never counted
  as changes. The metadata completeness of the latest snapshots is
  shown as a trend over time, computed from the stored snapshot
  fields only; an unreadable snapshot is labelled as such and no
  completeness value is claimed for it.
- **Clear snapshot history** — first lists the stored snapshots for
  one username (capture date, filename, size and total size, with
  unreadable snapshots marked), then deletes them only after an
  explicit `y`/`yes` confirmation; anything else keeps the history
  untouched. Only snapshot files are deleted.

### [9] Followers / Following Intelligence
Give two list files you already have — for example the exports from
module 6. Accepted formats:

- **TXT** — one username per line, for example `alice`
  (a leading @ and Instagram profile URLs are also understood).
- **CSV** — a `username` column (a header naming `username`,
  `user name`, `user` or `name` in any column is used; without a
  header the first column is read; comma, semicolon and tab
  delimiters work).
- **JSON** — a list of usernames, an object with a
  `followers`/`following`/`usernames` list, or a module 6 report
  envelope export.

UTF-8 and UTF-16 files from phone and Windows editors are read
correctly. When a module 6 export is partial, capped, declares a
different entry count, or declares itself the other list, the
preview says so before you confirm, and identical or empty lists
are called out as well.

Usernames are compared case-insensitively (`Alice` and `alice` are
the same account). Before comparing, INSTA EYE shows a preview for
each file — rows, unique usernames, duplicate entries and invalid
rows skipped with reasons — and asks for confirmation; cancelling
saves nothing. The result reports mutual followers, non-followers
(you follow them, they don't follow back), fans (they follow you,
you don't follow back), duplicate entries and invalid rows skipped.
Each result list exports as TXT/JSON/CSV plus full reports, always
with a fresh filename so earlier exports are never overwritten.
When duplicates were found, the duplicate usernames list can also
be exported as TXT (default), JSON or CSV. Everything is local:
the list files are only read, and nothing is transmitted.

### [10] Report History & Search
List all generated reports, newest first, search report filenames
and contents by keyword, or filter local reports by username, report
type, format and availability status, with duplicate detection.
Listings are paginated 20 reports per page for narrow phone
terminals: `n` shows the next page, `p` the previous page, and
`q` or blank finishes; the page position and total count are
always shown. Availability is shown as `has_unavailable`,
`complete`, or `legacy` for reports created before availability
metadata was recorded (legacy reports are never presented as
complete), and the availability filter accepts the same values.
Unreadable report files are skipped with a count, and symlinked
files are never followed. Only the generated layout is listed
(per-account `reports` folders and module 5 contact exports);
search matches owner folders too, accepts digits from any phone
keyboard, and treats the keyword as literal text. Oversized
reports are searched by name only and counted in the result,
and a scan that reaches its safety limit says so instead of
presenting a partial count as complete. After viewing a list, search or filter
result you can export the listing itself as TXT (default) or JSON
through the standard report envelope; the export carries listing
metadata only, never report contents, and existing files are
never overwritten. Filtering is fully local; nothing is
transmitted.

### [11] Username Intelligence
- **Validate username** — format check with clear reasons. Accepts a
  plain username, `@username` or a profile URL. The check runs
  entirely on this device and confirms the format only; whether a
  name is taken or available is not checked.
- **Similar usernames from dataset** — rank usernames from a TXT,
  CSV or JSON file you provide by similarity to a target username.
  A dataset preview first shows the row count, unique usernames,
  duplicate entries and invalid rows skipped with reasons. You can
  then set the minimum similarity from 0.00 (no resemblance) to
  1.00 (identical text) — a percentage such as 80%, a comma decimal
  such as 0,80, and digits from any phone keyboard are accepted;
  press Enter for the standard 0.50, raise it for closer matches
  only, or lower it to widen the search. The threshold used is
  shown exactly with the results, best matches first, and when more
  than the 20 shown names match, the exact total is stated.
- **Compare two usernames** — edit distance, similarity score, common
  prefix and suffix, with format validity for both names. The same
  similarity definition is used here and in the dataset search, so
  a pair scores identically in both views.

Similarity is a text observation: it measures how alike two names
look, and it does not prove the accounts belong to the same person,
who owns a name, or whether a name is available. Everything in this
module stays on this device; no network request is made.

### [12] Public Information Analysis
Full public-text analysis: analyze a public profile's bio and external
link, or paste public text directly. Use [12] for the complete text
picture; use [5] Public Contact Analyzer for publicly listed contacts
+ links from a profile (including caption scanning), and [8] Advanced
Profile Intelligence for profile analyze/compare/snapshots.
Reports public links (with domains, categories, duplicates and
malformed entries), contacts with confidence and source (including
contacts listed in the external link itself, exactly as in [5]),
and hashtags and mentions in any script in TXT/JSON/CSV/HTML. A URL
fragment or path segment is never reported as a hashtag or mention,
a malformed external link is listed with its reason, and every list
states its exact total behind the display bound. Links are
categorized from the text only and are never visited.
The profile path also shows metadata completeness (available, empty,
restricted and unavailable fields); when fields are restricted or
unavailable the result and report are clearly labelled partial, and
restricted fields are listed, never invented.
The pasted-text path asks for no username: the report target and
source are labelled `pasted public text`, every contact and link
carries that source, and the report records the input line and
character counts. Pasted text is bounded at 500 lines / 100,000
characters; text beyond the limit is labelled truncated and partial
in the result and the report warnings. Empty pasted text reports a
stable error code and saves nothing. Terminal escape sequences in
pasted or profile text are neutralized before display and saving.

### [13] Configuration Manager
View and change settings saved in `config.json`. The view shows the
config file location, file status, schema version, backup count and
the resolved absolute report and session folders (relative folders
resolve from the folder the tool was started in), and marks every
setting where an `INSTA_EYE_<SETTING>` environment override is in
force. Choose `[1]` to change a setting (confirmed before saving;
invalid or out-of-range values report a stable error code and
nothing is saved), `[2]` to save a validated configuration backup
next to `config.json`, `[3]` to restore a listed backup after
validation and confirmation (the current file is preserved first),
or `[4]` to reset all settings to defaults — the exact changes are
listed first and a recovery backup is saved; reports, downloads and
the saved session are never deleted by a reset, and environment
overrides still win afterwards. Editing a setting saves only that
setting: environment overrides are never written into the file, and
unknown non-secret keys already in the file are kept. A corrupt
config file is copied aside before any save replaces it, and a
symlinked config file is refused rather than followed.

Changing `report_dir` or `session_dir` warns that existing files
stay in the old folder and offers to copy them to the new one
(originals are never moved or deleted, existing destination files
and symlinks are skipped and counted). For `session_dir` only the
saved `session-*` files are copied, owner-only, and their contents
are never shown.

| Setting | Default | Meaning |
| --- | --- | --- |
| `report_dir` | `output` | Where reports and downloads are saved |
| `follower_cap` | `1000` | Max entries per followers/following fetch |
| `posts_limit` | `5` | Default posts/reels download count |
| `captions_scan_limit` | `10` | Captions scanned by module 5 |
| `log_level` | `WARNING` | DEBUG / INFO / WARNING / ERROR |
| `snapshot_retention` | `20` | Snapshots kept per username |
| `session_dir` | `.` | Where the session file is stored |
| `download_timeout` | `30` | Seconds to wait for an image download (5-120) |
| `download_retries` | `2` | Extra attempts after a temporary download failure (0-5) |
| `keep_original_filename` | `false` | Keep the profile-picture URL filename in module 2 (`true`/`false`) |

Settings precedence: built-in defaults, then `config.json`, then
`INSTA_EYE_<SETTING>` environment variables. For example, run with
`INSTA_EYE_LOG_LEVEL=DEBUG` for detailed diagnostic logging, or
`INSTA_EYE_POSTS_LIMIT=10` to change the default download count for
one session without editing the file. Environment values are
validated and clamped to the same safe ranges as file values.

### [14] About & Developer
Developer profile and official links for DARK IBRAHIM — Cyber
Security Researcher & Tools Developer. **WE DEFEND, NOT DESTROY.**
Sections cover the developer and project, both GitHub accounts
(DARK IBRAHIM and IBRAHIM WEB STUDIO), both official websites,
the Facebook personal profile, the personal Telegram user
account (@Hunter_1B4H14, not a channel), the Telegram channel
(@Darkhunterhex) and group (@DarkSovereign1), the developer's personal Instagram
(@darkibrahim20), TikTok (@bughunter82),
technology stack, security and privacy, responsible OSINT, the
legal disclaimer, and license and credits. Choose
`[5] Open a link` to open any listed link in your browser, or
long-press / select the URL text to copy it; if no browser can
start, the exact URL is shown for manual copying. Blank input or
`[0]` goes back. Typing `about` at the main menu opens this
screen too. The About screen is fully local: it collects nothing
and sends nothing.

### [99] Exit Tool
Clean exit.

## Reading errors

Status lines carry a text label (SUCCESS, WARNING, ERROR, LOGIN
REQUIRED, RATE LIMITED, NO RESULTS, CANCELLED) and many failures
include a stable error code (for example `IE-2002` login required,
`IE-3001` rate limited) with a safe next step. A restricted field
reports its status while the remaining public fields still load.
See [TROUBLESHOOTING.md](TROUBLESHOOTING.md) for common problems.

Example session (illustrative):

```
python3 main.py
```

Choose `1`, then enter a username, an `@username`, or a profile URL.
The profile summary and field availability line print on screen. At the
save-format prompt, press Enter for `<username>_info.txt` (or enter
`json`), saved under `output/<username>/`.

## Safe shutdown

Press `99` at the menu, or `Ctrl+C` at any prompt, to exit cleanly.
A blank answer cancels the current prompt. Downloads write through a
temporary file, so interrupting one never replaces a good file with
a partial one. Logging out (module 7) deletes the session file.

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
