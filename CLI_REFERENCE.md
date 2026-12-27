# CLI Reference — DARK IBRAHIM INSTA EYE v5.1.0

INSTA EYE is an interactive terminal application. The command-line
options below print information and exit; running with no arguments
opens the dashboard and menu.

## Start commands

All three start the same application from the project folder:

```
python3 main.py
```

```
python3 -m insta_eye
```

After installing the package itself (`python3 -m pip install .`), the
console command is also available:

```
insta-eye
```

## Options

Actual `--help` output:

```
usage: insta-eye [-h] [--version] [--diagnostics]

DARK IBRAHIM INSTA EYE - Instagram OSINT & Scraper Suite. Run without
arguments for the interactive menu.

options:
  -h, --help     show this help message and exit
  --version      show program's version number and exit
  --diagnostics  show Python/dependency diagnostics for this interpreter and
                 exit
```

| Option | What it does | Exit code |
| --- | --- | --- |
| *(none)* | Opens the interactive dashboard and menu | `0` on clean exit (`99`, blank/EOF, or `Ctrl+C`) |
| `-h`, `--help` | Prints the help text above and exits; the menu does not open | `0` |
| `--version` | Prints `DARK IBRAHIM INSTA EYE v5.1.0` and exits | `0` |
| `--diagnostics` | Prints the Python in use, environment (Termux / Kali NetHunter / Linux), architecture, pip version, and the status of every dependency in that interpreter, with the exact repair command when something needs attention | `0` |
| Any other argument | Prints a usage error; the menu does not open | `2` |

Examples:

```
python3 main.py --help
```

```
python3 main.py --version
```

```
python3 main.py --diagnostics
```

## Environment variables

- `NO_COLOR=1` — plain output without colour codes.
- `INSTA_EYE_<SETTING>` — one-session setting override, for example
  `INSTA_EYE_LOG_LEVEL=DEBUG` or `INSTA_EYE_POSTS_LIMIT=10`. Values are
  validated and clamped to the same safe ranges as `config.json`.
  See [USAGE.md](USAGE.md) for the full settings table.

## Interactive input

- Enter a menu number (`1`–`13`) and follow the prompts.
- A blank answer cancels the current prompt and returns to the menu.
- `99` exits the tool. `Ctrl+C` also exits cleanly.
- Username prompts accept a plain username, an `@username`, or a
  pasted Instagram profile URL such as
  `https://www.instagram.com/<username>/`.

---

Developer: **DARK IBRAHIM** — https://github.com/darkibrahim193-tech —
Telegram @Hunter_1B4H14
