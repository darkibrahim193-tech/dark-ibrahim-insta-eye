# Security Policy — DARK IBRAHIM INSTA EYE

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
  saved with owner-only (`600`) permissions where the filesystem
  supports them.
- Logging out (module 7) deletes the session file.
- The included `.gitignore` keeps session files, local configuration
  and output data out of git.
- Expired or invalid sessions are reported clearly so you can log in
  again with your own account.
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

## Reporting a security issue

Contact DARK IBRAHIM on Telegram: @Hunter_1B4H14. Please include the
tool version, your platform (for example Kali NetHunter, Termux, Arch
Linux) and steps to reproduce.
