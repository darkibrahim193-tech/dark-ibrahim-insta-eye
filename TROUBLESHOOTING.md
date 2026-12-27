# Troubleshooting — DARK IBRAHIM INSTA EYE v5.1.0

Start with the built-in diagnostics. It names the exact Python in
use, the environment, the architecture, and every dependency's real
state in that interpreter:

```
python3 main.py --diagnostics
```

Always install with `python3 -m pip`, never a bare `pip`: a bare
`pip` can belong to a different Python, which leaves the tool unable
to see packages that appear installed.

## Instaloader not detected

- **Symptom:** `instaloader is not installed`, or diagnostics shows
  `instaloader missing`.
- **Likely cause:** the package was installed for a different Python
  (bare `pip`), or the virtual environment is not active.
- **Check:** `python3 main.py --diagnostics` — compare the Python it
  names with the Python you installed into.
- **Fix:** activate the environment, then run the exact install
  command diagnostics prints:

```
source .venv/bin/activate
```

```
python3 -m pip install -r requirements.txt
```

## Python / pip interpreter mismatch

- **Symptom:** pip reports success, but the tool still reports a
  missing package.
- **Likely cause:** `pip` and `python3` point at different
  interpreters.
- **Check:** diagnostics prints the pip version for the Python in
  use.
- **Fix:** install with `python3 -m pip install -r requirements.txt`
  and start the tool with the same `python3`.

## Dependency installation failure

- **Symptom:** diagnostics shows `import_error` or
  `version_mismatch` for a package.
- **Likely cause:** a broken install, or a version outside the
  supported range in `requirements.txt`.
- **Check:** `python3 main.py --diagnostics`.
- **Fix:** run the repair command diagnostics prints. It reinstalls
  supported versions into the Python that runs the tool.

## Virtual environment problems

- **Symptom:** `externally-managed-environment` from pip, or packages
  vanish between runs.
- **Likely cause:** installing into the system Python, or forgetting
  to activate `.venv` on a later run.
- **Fix:** create and activate the environment every session:

```
python3 -m venv .venv && source .venv/bin/activate
```

```
python3 -m pip install -r requirements.txt
```

## Login required for a field

- **Symptom:** a field such as the external URL shows an unavailable
  or login-required status while other public fields load normally.
- **Cause:** Instagram serves that field only to a logged-in session.
  INSTA EYE works with publicly available information, and some
  fields require your own login.
- **Fix:** log in with your own account using module **7**, then run
  the module again. One restricted field never stops a module.

## Rate limiting (429)

- **Symptom:** a `RATE LIMITED` status or an `IE-3001` error code.
- **Cause:** Instagram is limiting requests from this connection.
- **Fix:** wait a while before trying again, and keep request counts
  modest (for example the `follower_cap` and `posts_limit` settings).
  INSTA EYE respects rate limits and server `Retry-After` guidance.

## Network timeouts

- **Symptom:** a timeout or connection error during a download or
  profile fetch.
- **Cause:** a slow or interrupted connection.
- **Fix:** check the connection and retry. For image downloads you
  can raise `download_timeout` (5–120 seconds) in module **13** or
  with `INSTA_EYE_DOWNLOAD_TIMEOUT=60`. Temporary failures are
  retried a bounded number of times (`download_retries`, 0–5).

## Invalid profile URL or username

- **Symptom:** the prompt rejects the input before any request.
- **Cause:** usernames accept letters, digits, dots and underscores;
  profile URLs must be `instagram.com/<username>` links. Post, reel,
  story and explore links are not profile references.
- **Fix:** enter a plain username, an `@username`, or a profile URL
  such as `https://www.instagram.com/<username>/`.

## Unsupported content

- **Symptom:** a download reports an unsupported or invalid file.
- **Cause:** the returned bytes are not a supported image
  (JPEG/PNG/WebP/GIF), or the content does not match its type.
- **Fix:** retry later; the file is only saved after its real format
  is verified, so nothing partial or mismatched is kept.

## Download permission errors

- **Symptom:** saving fails with a permission or disk error.
- **Cause:** the report directory is not writable, or storage is
  full.
- **Fix:** choose a writable `report_dir` in module **13**, keep the
  project inside your home directory, and free up storage. Existing
  files are never overwritten; a numbered name is used instead.

## Invalid configuration

- **Symptom:** a setting is ignored, clamped, or reported as a
  problem at startup.
- **Cause:** `config.json` values outside their safe ranges, or the
  wrong type.
- **Fix:** open module **13** to view current values and set them
  again. A corrupted `config.json` falls back to safe defaults
  without deleting your data. Precedence is defaults, then
  `config.json`, then `INSTA_EYE_<SETTING>` environment variables.

## Missing optional dependencies

- **Symptom:** diagnostics marks `rich` or `pyfiglet` as missing
  (optional).
- **Effect:** the tool runs with the plain-text interface; every
  module still works.
- **Fix:** `python3 -m pip install -r requirements.txt` for the
  styled interface.

## ARM64 installation problems

- **Symptom:** pip tries to build a package from source on a phone.
- **Cause:** an outdated package index or an unusual Python build.
  The current dependency set installs from ready-made wheels or pure
  Python packages on ARM64.
- **Fix:** update first (`pkg upgrade` on Termux, `apt update` in
  NetHunter), recreate `.venv`, and retry. On Termux, a package the
  system itself provides can be installed with
  `pkg install python-<name>` and used by running the tool without
  the virtual environment.

## Termux storage restrictions

- **Symptom:** files cannot be saved, or permissions behave oddly in
  shared storage.
- **Fix:** keep the project inside the Termux home directory, where
  file permissions stay simple, and set `report_dir` to a folder
  there. No root is needed.

## Kali NetHunter Rootless

- **Symptom:** `apt` asks for permission, or pip refuses the system
  Python.
- **Fix:** root is not required for normal use. Prefix the `apt`
  command with `sudo` only if it asks, and always use the `.venv`
  workflow from [INSTALL.md](INSTALL.md). `nethunter -r` is not
  needed.

## Security checkpoint or 2FA

- **Symptom:** login pauses for a checkpoint or a code.
- **Fix:** approve "This was me" in the official Instagram app on
  the same connection, and enter the 2FA code from your authenticator
  app or SMS when prompted. Never share your password, OTP, 2FA code
  or session file with anyone.

## Still stuck

Run `python3 main.py --diagnostics`, note the tool version, your
platform and the exact message, and contact DARK IBRAHIM on Telegram:
@Hunter_1B4H14. Never send your password, OTP or session file.

---

Developer: **DARK IBRAHIM** — https://github.com/darkibrahim193-tech —
Telegram @Hunter_1B4H14
