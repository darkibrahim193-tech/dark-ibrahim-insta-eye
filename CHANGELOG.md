# Changelog — DARK IBRAHIM INSTA EYE

All notable changes to this project are documented here.

## [Unreleased]

- License changed from MIT to the INSTA EYE — Free Personal Use,
  Source-Available Proprietary License (same policy as SafePhone BD):
  free for everyone for personal, non-commercial use; commercial use,
  redistribution, republishing, distributing modified versions and
  rebranding or claiming the source code as your own require prior
  written permission from DARK IBRAHIM. Copyright notices added to
  first-party source files, README and the About screen, plus the
  SafePhone BD-style ownership system: COPYRIGHT-MANIFEST.json
  SHA-256 fingerprints, report watermarks, live About status
  (ATTRIBUTION INTACT / MODIFIED COPY) and Ed25519 release-signature
  verification (RELEASE SIGNATURE NOT VERIFIED until the owner
  signs an official release). 697 tests passing.

## [5.1.0] - 2026-12-27

Quality recovery pass: reliability, security hardening and test depth,
with every existing module and workflow preserved.

- Dashboard banner is now big straight red DARK EYE block
  letters on an exact grid (owner-directed; R leg and Y stem
  aligned, no slanted figlet), with a larger, perfectly
  mirror-symmetric yellow eye picture below it (39 columns,
  centred iris and pupil); it fits 40-column phone terminals.
  Developer credit remains DARK IBRAHIM everywhere.

- Phase 15 final integration QA: registry, dispatch, cross-tool
  data flow, dependency detection, About links, documentation and
  the complete test suite verified together (684 tests passing,
  Ruff and Mypy clean). Release preparation notes refreshed to
  match the current package; version 5.1.0.

- Developer branding: the package now carries only the developer's
  approved sketch logo (`assets/dark-ibrahim-copyright-logo.png`);
  a previously bundled, unreferenced legacy image was removed from
  the package.
- Comprehensive all-tools test pass: the full suite (684 tests)
  passes in a clean environment, including two stale test
  expectations updated for the About menu entry and the labelled
  Telegram group and TikTok handles; the README test badge now
  shows the verified total.
- About & Developer screen (menu 14, or type `about`): premium
  developer profile for DARK IBRAHIM — Cyber Security Researcher
  & Tools Developer, WE DEFEND, NOT DESTROY. — with both GitHub
  accounts, both official websites, the Facebook personal
  profile, the personal Telegram user account, the Telegram
  channel and group as
  clearly labelled, openable links from one centralized profile
  configuration, plus technology stack, security and privacy,
  responsible OSINT, legal disclaimer and MIT license credits,
  and the developer's personal Instagram (@darkibrahim20) and
  TikTok (@bughunter82).
  Modules 1-13 and the version are unchanged.
- Tool 13 (Configuration Manager) independent-audit hardening:
  unknown non-secret keys and the new schema version survive a save
  while secret-looking keys are removed and never backed up or
  shown; editing one setting no longer writes environment
  overrides or stale values for other settings into the file;
  validated backup and restore, a reset that lists its changes and
  saves a recovery backup first, and a corrupt config file copied
  aside before any save replaces it; BOM and UTF-16 config files
  load, duplicate keys and invalid JSON constants are reported, a
  symlinked config file is refused instead of silently replaced,
  and strict validation rejects values that would otherwise be
  silently changed into different settings.
- Tool 12 (Public Information Analysis) independent-audit
  hardening: www links are no longer truncated to a one-letter
  domain, an IPv6 link cannot crash the analysis, and a link with
  embedded credentials is reported malformed with the secret
  redacted instead of being listed (or read as an email address);
  hashtags in any script are reported whole instead of truncated
  to their ASCII prefix, URL fragments and path segments are no
  longer reported as hashtags or mentions, and invalid mentions
  are skipped instead of truncated into different usernames;
  contacts listed in the external link itself are included with
  their source exactly as in module 5, a malformed external link
  is listed with its reason instead of silently vanishing, and
  every bounded list states its exact total; text cut at the
  analysis limit drops its partial final token so a sliced
  contact is never reported as a shorter, different one, and the
  screen shows counts with duplicate and malformed link detail
  instead of listing every link twice.
- Tool 11 (Username Intelligence) independent-audit hardening:
  compare and dataset search now share one similarity definition,
  so a transposed pair scores identically in both views, and an
  overlong input can no longer look near-identical through the
  distance cap; a profile-URL target excludes itself from its own
  results and a double-at name is not treated as valid; the threshold
  prompt accepts percentages, comma decimals and digits from any
  phone keyboard while rejecting ambiguous notation, and the
  threshold is displayed exactly instead of rounded; non-string
  dataset rows never become plausible usernames and a plain string
  dataset is not searched character by character; the exact match
  total is stated behind the top-20 list, empty and target-only
  datasets are named before the threshold prompt, quoted dataset
  paths work, look-alike letters are called out, and large
  dissimilar datasets are pruned by a shared-character bound
  instead of scoring every row.
- Tool 10 (Report History & Search) independent-audit hardening:
  only the generated report layout is listed or searched, owner
  folders are authoritative for hyphenated usernames, invalid
  filename timestamps are not presented as capture times, a scan
  that reaches its safety limit is reported instead of silently
  truncating, search folds digits from any phone keyboard and
  Unicode forms and matches owner folders, HTML entities and
  escaped JSON text, oversized reports are counted when their
  content cannot be searched or hashed for duplicates,
  availability recorded in any shape is honoured and malformed
  JSON constants are skipped with a count, a blank search keyword
  is rejected instead of listing everything, username filters
  accept profile URLs, and exported TXT listings can never
  contain terminal escapes or forged lines.
- Tool 09 (Followers / Following Intelligence) independent-audit
  hardening: UTF-8-with-BOM and UTF-16 list files read correctly in
  every format, invalid-row reasons name the rule actually broken,
  JSON booleans/null/floats/nested values count as invalid instead
  of becoming plausible usernames, module 6 envelope metadata is
  surfaced in the preview (partial/capped lists, declared-count
  and reported-count gaps, and a file that declares itself the
  other list), semicolon/tab CSV and `User Name` headers work, profile-URL rows are understood, row bounds are
  enforced while parsing so oversized lists are refused without
  loading them whole, identical/empty lists are called out before
  confirming, and a failed save never leaves a partial export set.
- Tool 08 (Advanced Profile Intelligence) independent-audit
  hardening: unavailable counts and flags are reported as unknown
  instead of zero or "No", corrupt huge counts cannot overflow the
  ratio, comparing an account with itself fetches nothing and
  numeric deltas with percentages are shown on screen, long-text
  and link-list bounds are reported instead of silently truncating,
  snapshot records are bounded and correctly typed with
  filename-safe stamps, symlinked, non-finite or wrong-username
  snapshots are skipped and counted instead of diffed, inventory
  totals cover every snapshot, and a snapshot or report storage
  failure keeps the analysis already collected.

- Tool 07 (Login to Instagram) independent-audit hardening: session
  saving is atomic, so an interrupted save never replaces a working
  session with a partial one, and storage that cannot set owner-only
  permissions is reported plainly; a rate limit, checkpoint or
  connection failure while loading a saved session stops the flow
  instead of adding a password attempt, login messages never echo
  raw server error text, a saved session belonging to a different
  account is refused and cleared, empty session files and future
  saved times are reported honestly, a crowded session folder still
  finds the saved session, usernames pasted as profile URLs are
  normalized everywhere, the 2FA code and module choices accept
  digits from any phone keyboard, and logout verifies the in-memory
  login is cleared.

- Tool 06 (Followers / Following List) independent-audit
  hardening: JSON exports now carry the complete username list
  at any size so TXT, JSON and CSV always match, a failed export
  removes its partial set instead of leaving it behind, the cap
  prompt accepts digits from any phone keyboard and rejects
  digit floods without crashing, collection stops with a partial
  checkpoint when duplicate or invalid entries flood the scan,
  progress and checkpoint cadence scale with large caps,
  checkpoint timestamps are validated and old checkpoints are
  flagged before resume, the pre-flight shows the profile's
  reported counts and the summary names a list that was not
  fetched, and output-folder failures report a stable error
  code.

- Tool 05 (Public Contact Analyzer) independent-audit hardening:
  extraction now reports landline and side-by-side numbers whole,
  merges one number listed in national and international form
  into a single contact naming every source, normalizes Bengali
  and other digit scripts, and reports a number listed in a
  public WhatsApp link; prices, ranges, opening hours, dotted
  addresses, hashtags, mentions and email local parts are no
  longer reported as phone numbers, overlong email local parts
  are rejected instead of truncated, hostile caption text scans
  in bounded time, control characters never reach an export,
  and output-folder failures report a stable error code.

- Tool 04 (Download Stories) independent-audit hardening: each
  story or highlight item is matched to its own structure- and
  SHA-256-verified file, so items sharing a filename are each
  downloaded and counted separately and a duplicated item is
  skipped without double-counting; only validated shortcode or
  media-ID values are shown in the failed list; progress never
  passes the reported item total; a list failure in one section
  is reported in the summary while collected containers and the
  other section still run (rate-limit and login responses still
  stop the run immediately); the scope prompt accepts digits
  from any phone keyboard; and output-folder failures report a
  stable error code.

- Tool 03 (Download Posts / Reels) independent-audit hardening:
  a post is reported downloaded only when its verified media
  files are complete (carousel item counts included), caption
  sidecars are no longer counted as verified media, truncated
  photo and video files are detected by container structure
  before the SHA-256 check, already-downloaded matching requires
  the exact filename stem or a whole shortcode component, the
  post-count prompt and config default are strictly validated
  to the 1-50 range, and output-folder failures report a stable
  error code.

- Tool 02 (Download Profile Picture HD) independent-audit hardening:
  the HD picture URL is preferred when published, downloaded
  images are structure-verified complete (PNG/JPEG/GIF/WebP) so a
  truncated transfer is never saved as verified, JPEG dimensions
  are read across large metadata segments, invalid or encoded
  `Content-Length` values no longer reject a complete picture,
  duplicate detection covers any existing image name in the
  folder, progress never exceeds 100%, and output-folder failures
  report a stable error code.

- Tool 01 (Profile Info Scraper) independent-audit hardening: the
  saved TXT report neutralizes terminal escape and bidi sequences
  in profile text, an unavailable username is labelled instead of
  shown as a bare `@`, output-folder failures (including a
  symlinked user folder pointing outside the report directory)
  report a stable error code and still attempt the snapshot, a
  server-returned username that is not a valid path component
  skips snapshot tracking with a coded warning, negative counts
  are treated as unavailable, and untrusted profile text is
  bounded for low-memory devices.
- Function 13 (Configuration Manager) professional upgrade: the
  settings view shows the config file location and the resolved
  absolute report and session folders (relative folders resolve
  from the folder the tool was started in), and marks every
  setting where an `INSTA_EYE_<SETTING>` environment override is
  in force. Invalid or out-of-range edits report a stable error
  code and save nothing. Changing the report or session folder
  warns that existing files stay in the old folder and offers a
  bounded, symlink-safe copy to the new folder — originals are
  never moved or deleted, existing destination files are skipped
  and counted, and saved session files copy owner-only with
  contents never shown. A confirmed reset restores defaults
  without deleting reports, downloads or the saved session, and
  environment overrides still win afterwards.
- Function 12 (Public Information Analysis) professional upgrade:
  the menu and the module now carry a clear role guide — [5]
  publicly listed contacts + links from a profile, [8] profile
  analyze/compare/snapshots, [12] full public-text analysis of a
  profile or pasted text. The profile path shows metadata
  completeness and labels restricted/unavailable results partial
  in the view and the report envelope. The pasted-text path asks
  for no username: reports carry an honest `pasted public text`
  target and source, every contact and link keeps that source,
  and the report records input line/character counts with
  truncation labelling at the 500-line / 100,000-character
  limit. Empty pasted text reports a stable error code, and
  terminal escape sequences in pasted or profile text are
  neutralized before display and saving. Links are categorized
  from the text only and are never visited.
- Function 11 (Username Intelligence) professional upgrade: the
  similar-usernames search now shows a dataset preview first —
  rows, unique usernames, duplicate entries and invalid rows
  skipped with reasons — then offers an optional minimum
  similarity threshold from 0.00 to 1.00 (Enter keeps the standard
  0.50; invalid entries report a stable error code and reprompt).
  The threshold used is shown with the ranked results, and the
  comparison view presents its verdicts with the same note:
  similarity is a text observation only and does not prove the
  accounts belong to the same person. Validation confirms format
  on-device with clear reasons and coded errors; whether a name is
  taken or available is not checked, and no network request is
  made. Missing, malformed or symlinked dataset files report a
  stable error code.
- Function 10 (Report History & Search) professional upgrade:
  report listings are paginated 20 per page with next/previous
  navigation, page position and total count, sized for narrow
  phone terminals; availability is shown as `has_unavailable`,
  `complete` or `legacy` for reports created before availability
  metadata was recorded, and filtering accepts the same values.
  Unreadable report files are skipped with a count and symlinked
  files are never followed. Any list, search or filter result can
  be exported as a TXT (default) or JSON listing through the
  standard report envelope, carrying listing metadata only and
  never overwriting existing files. History stays fully local.
- Function 09 (Followers / Following Intelligence) professional
  upgrade: the module shows the accepted list formats with examples
  (TXT one username per line, CSV with a username column in any
  position, JSON list or module 6 envelope export), then a
  row-count preview for each file — rows, unique usernames,
  duplicate entries and invalid rows skipped with reasons — with
  confirm/cancel before comparing. Duplicate entries are now
  counted from the files as provided, results export collision-safe
  as TXT/JSON/CSV plus full reports, and the duplicate usernames
  list can be exported as TXT (default), JSON or CSV through the
  standard report envelope. Comparison stays case-insensitive and
  fully local; malformed, oversized, missing or symlinked list
  files report a stable error code.
- Function 08 (Advanced Profile Intelligence) professional upgrade:
  comparing two profiles now produces a clearly labelled partial
  comparison when one side cannot be loaded — the available profile
  in full, the unavailable side with its stable error code and next
  step, and no similarity verdict from one side alone; rate-limit,
  login, session and checkpoint responses stop further fetching.
  Snapshot changes add a metadata-completeness trend across the
  latest snapshots, computed from stored fields only, with
  unreadable snapshots labelled and never given an invented value.
  Clearing snapshot history first lists every stored snapshot
  (date, filename, size, total size) and deletes only after an
  explicit confirmation, touching snapshot files only.
- Function 07 (Login to Instagram) professional upgrade: the
  dashboard and module 7 show the real session state (logged in
  with the saved session's age, a saved session waiting to load,
  or not logged in) without ever displaying session contents, a
  saved session can be loaded or deleted from module 7, an expired
  or invalid saved session reports its stable error code and
  continues straight to a fresh password login, and a security
  checkpoint shows guided official-app steps. Login, 2FA and
  logout outcomes carry stable error codes, logout with no session
  says so clearly, and a symlink at the session path is never
  followed.
- Function 06 (Followers / Following List) professional upgrade:
  a pre-flight summary (account, list, cap, destination, login
  state, account access, existing exports and checkpoint) with
  confirm/cancel, strict cap validation with a warning above 1000
  entries per list, measurable collected/cap progress with elapsed
  time and users/min, and per-list exported, duplicate,
  invalid-skipped and resumed counts. Interrupted or hard-stopped
  lists are labelled partial and kept in a local owner-only
  checkpoint for resume and deduplicated merge on the next run; a
  completed export clears its checkpoint, while a corrupted,
  mismatched or symlinked checkpoint is ignored without touching
  existing exports. Completed TXT/JSON/CSV exports form a
  collision-safe aligned set, JSON carries the standard report
  envelope, and the summary includes a local-retention reminder.
- Function 05 (Public Contact Analyzer) professional upgrade:
  results now save to `public_contacts.txt` (or `.json` / `.csv`
  through the standard report envelope, blank keeps TXT) without
  overwriting existing files; earlier `emails_phones.txt` files are
  left untouched and remain readable in Report History & Search.
  Caption scanning shows measurable progress with scanned/skipped
  counts by reason and elapsed time, and a rate-limit or login
  response stops the scan with the result clearly labelled partial.
  Every contact carries its source (bio, external link or caption)
  and confidence, and obscured contact text is reported only as
  written, never guessed.
- Function 04 (Download Stories) professional upgrade: a scope
  choice (active stories, highlights, or both; blank keeps active
  stories), a pre-flight summary (account, scope, destination,
  login state, account access, 100-item safety cap) with
  confirm/cancel before downloading, per-item progress with elapsed
  time, SHA-256 resume-skip of items whose media files already pass
  the integrity check, and a downloaded/skipped/failed summary with
  failed item labels. No active stories, login required, an expired
  session, a restricted account, a rate limit and a security
  checkpoint each report their own outcome with a stable error code
  and next step; rate-limit and login-required responses stop the
  run immediately.
- Function 03 (Download Posts / Reels) professional upgrade:
  a pre-flight summary (requested count, destination, login state,
  account access) with confirm/cancel before downloading, post-count
  progress with elapsed time, SHA-256 resume-skip of posts whose
  media files already pass the integrity check, a
  downloaded/skipped/failed summary with failed shortcodes, and one
  user-confirmed retry round for failed posts only. Rate-limit and
  login-required responses stop the run immediately, and an invalid
  post count is rejected with a clear error code instead of being
  silently adjusted.
- Function 02 (Download Profile Picture) professional upgrade:
  picture-host resolution is re-checked immediately before every
  request and redirect hop with mixed, canonical-name and embedded
  private-address answers refused and resolution failures failing
  closed; the completion display shows format, dimensions, size and
  the verified SHA-256 for both new and duplicate downloads; and an
  opt-in `keep_original_filename` setting (default off) keeps the
  sanitized picture URL filename with the extension corrected to
  the real image format.
- Phase 11 independent audit: release packaging cleaned of tool caches;
  packaging-hygiene regression tests added.
- Function 01 (Profile Info Scraper) professional upgrade: field
  availability summary line, optional txt/json save format (blank keeps
  the `<username>_info.txt` default, JSON uses the standard report
  envelope), existing info files are never overwritten, and save or
  snapshot write failures report a stable error code without losing
  the rest of the result. Plain-terminal status lines now wrap to the
  terminal width like the Rich interface.

### Added
- System integration pass: every module failure now surfaces its
  stable error code (for example `[IE-2002]`) with a safe next step
  through one centralized handler; login and username tools accept
  the same username/@username/profile-URL formats as every other
  module; comparison timestamps report unknown instead of a
  fabricated collection time; posts download completion wording
  distinguishes done, stopped-early and no-posts outcomes; report
  filter inputs are validated with clear feedback.
- Documentation and developer experience modernization: new
  CLI_REFERENCE.md, TROUBLESHOOTING.md, ARCHITECTURE.md and
  DEVELOPMENT.md guides; README, INSTALL, USAGE, SECURITY and
  CONTRIBUTING refreshed against the actual implementation, with
  documentation accuracy checks in the automated test suite.
- Cross-platform and installation modernization: `--diagnostics` now
  identifies the environment (Termux / Kali NetHunter / Linux), the
  architecture and the pip version, and marks rich/pyfiglet as the
  optional presentation packages they are; the tool also runs as
  `python3 -m insta_eye`; INSTALL.md gains Termux virtual-environment
  steps, rootless NetHunter guidance, uninstall instructions and a
  dependency-troubleshooting table.
- Advanced analysis: public link intelligence (normalization,
  duplicate and malformed detection, transparent rule-based
  categories, source labels — links are never visited), profile
  comparison with exact/similar/different/missing text verdicts,
  metadata completeness and observation-only consistency notes,
  structured report schema with target/source/unavailable/
  warnings/limitations in TXT, JSON, CSV and HTML, local report
  filtering by username, type, format and availability with
  duplicate detection, and snapshot change tracking that
  distinguishes real changes from newly unavailable fields, with
  explicit snapshot-history cleanup.
- Premium UI/UX modernization: a consistent design system (matte
  black, blood-red borders, cyan labels, yellow menu numbers), a
  dashboard with real session and dependency status, logically
  grouped menu categories with every number visible on narrow phone
  screens, labelled status states (SUCCESS, WARNING, ERROR, LOGIN
  REQUIRED, RATE LIMITED, NO RESULTS, CANCELLED), clearer prompts
  with accepted-format hints, grouped settings view, `NO_COLOR`
  support and a wrapping plain-text fallback.
- Security and privacy hardening: profile-picture downloads only
  reach public HTTPS hosts (private/internal addresses and unsafe
  redirects are refused), terminal output strips escape sequences
  from profile text, log lines cannot be forged by crafted input,
  credential redaction covers JSON, cookie headers and URLs, and
  local files are never left world-readable.
- Downloader integrity engine: profile pictures stream to disk with
  SHA-256 verification, the saved extension always matches the real
  image format, existing files are never overwritten, identical
  downloads are reported as duplicates, incomplete downloads are
  discarded, and posts/stories report how many saved files passed
  the integrity check. New structured error codes IE-6001 to
  IE-6008 cover download and filesystem failures.
- Username prompts accept a plain username, an `@username`, or a
  pasted Instagram profile URL, reduced to the canonical username.
- Structured error codes (for example `IE-2002` login required,
  `IE-3001` rate limited) with a safe troubleshooting suggestion
  for every failure category.
- Per-field profile metadata: every field reports whether it is
  available, empty, restricted or unavailable, with its source and
  collection time, alongside the existing profile data.
- Image downloads honour a server `Retry-After` delay, with
  configurable `download_timeout` and `download_retries` settings.
- Configuration precedence: defaults, then `config.json`, then
  `INSTA_EYE_<SETTING>` environment variables (for example
  `INSTA_EYE_LOG_LEVEL=DEBUG`), validated to the same safe ranges.
- Log and error-message redaction: credential-shaped values are
  masked automatically before they reach the terminal or log output.
- Architecture regression tests covering import integrity, module
  boundaries, menu dispatch coverage and configuration precedence.
- `python3 main.py --diagnostics`: shows the Python in use and the
  status/version of every dependency in that interpreter, with the
  exact repair command.
- Restricted profile fields (for example an external URL that needs
  a login) now show an explicit unavailable status while every other
  public field still loads; one restricted field never stops a module.
- Module 5 is now named Public Contact Analyzer: it analyzes contact
  details the account owner publicly listed in the bio, external link
  and captions.
- `python3 main.py --help` and `--version` command-line options.
- Plain-text terminal fallback: the dashboard, menu and reports work
  even where the optional `rich` styling library is unavailable, and
  the banner panel fits narrow phone terminals.
- WebP profile image dimension parsing.
- `pyproject.toml` package metadata and a GitHub Actions test workflow
  (Python 3.9-3.12).
- Additional regression tests for restricted profile fields and
  dependency diagnostics.

### Improved
- Configuration loading tolerates hand-edited values of the wrong
  type and falls back to safe defaults instead of stopping.
- Corrupted snapshots, malformed list files and broken dependency
  metadata are reported clearly and never stop a module.
- Profile picture downloads: HTTPS-only URL validation, real image
  content validation, declared-size check, and automatic retry with
  backoff on transient network errors. Rate limits are reported,
  never retried automatically.
- Session files are created owner-only from the first byte, logout
  always removes the saved session, and a successful login is kept
  even if saving the session file fails.
- Same-second snapshots and reports keep correct chronological order
  and never overwrite each other.
- CSV exports neutralize spreadsheet formula injection.
- Email domains are no longer reported as @mentions, grouped dates
  are no longer reported as phone numbers, and bare external URLs
  (without a scheme) are analyzed.
- Username list files get a clear error for unsupported JSON shapes
  and a generous size guard; similar-username results are deduplicated.
- Stories downloads stop at a safety cap of 100 items.
- `requests` minimum raised to 2.32.4.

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
