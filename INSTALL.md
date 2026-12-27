# Installation Guide — DARK IBRAHIM INSTA EYE v5.1.0

INSTA EYE is pure Python (3.9+) with lightweight dependencies, so it
runs on Android terminals, Kali NetHunter, Kali Linux, Arch Linux,
Debian/Ubuntu and any standard Linux terminal, on ARM64 and x86_64.

Dependencies (from `requirements.txt`):

```
instaloader>=4.13,<5
requests>=2.32.4,<3
rich>=13.7,<15
pyfiglet>=0.8,<2
```

## Kali NetHunter Rootless (ARM64)

Open the NetHunter terminal (Kali shell) and run. Root is not
required; if `apt` asks for permission, prefix the same command
with `sudo`:

```
apt update && apt install -y python3 python3-pip python3-venv git
```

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

```
python3 main.py
```

NetHunter notes:

- Use `apt` for system packages inside the Kali environment.
- The virtual environment keeps the tool's packages separate and
  avoids externally-managed-environment messages from pip.
- On later runs: `cd dark-ibrahim-insta-eye && source .venv/bin/activate && python3 main.py`

## Termux (ARM64)

```
pkg update && pkg install -y python git
```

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

```
python3 main.py
```

Termux notes:

- Use `pkg` for system packages; `python3 -m pip` installs the Python
  dependencies into the same Python that runs the tool.
- No root is needed. Keep the project inside your Termux home
  directory so file permissions stay simple.
- All current dependencies install from ready-made wheels or pure
  Python packages on ARM64, so no compiler is required. If a build
  is ever attempted and fails, update first with `pkg upgrade`, then
  retry; for a package Termux itself provides, install it with
  `pkg install python-<name>` and run the tool without the virtual
  environment so that Python can see it.
- On later runs: `cd dark-ibrahim-insta-eye && source .venv/bin/activate && python3 main.py`

## Kali Linux

```
sudo apt update && sudo apt install -y python3 python3-pip python3-venv git
```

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

```
python3 main.py
```

## Debian / Ubuntu

```
sudo apt update && sudo apt install -y python3 python3-pip python3-venv git
```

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

```
python3 main.py
```

## Arch Linux

```
sudo pacman -Syu python python-pip git
```

```
git clone https://github.com/darkibrahim193-tech/dark-ibrahim-insta-eye.git
```

```
cd dark-ibrahim-insta-eye
```

Arch Python follows PEP 668 (externally managed environment), so use
a virtual environment:

```
python3 -m venv .venv && source .venv/bin/activate
```

```
python3 -m pip install -r requirements.txt
```

```
python3 main.py
```

## Any Linux terminal (generic)

Works on any distribution with Python 3.9+:

1. Install Python 3.9 or newer and git with your package manager.
2. Clone the repository and enter the folder.
3. Create a virtual environment: `python3 -m venv .venv`
4. Activate it: `source .venv/bin/activate`
5. Install dependencies: `python3 -m pip install -r requirements.txt`
6. Run the tool: `python3 main.py`

## ARM64 / AARCH64

The dependency set installs on ARM64 from ready-made wheels or pure
Python packages; no compiler is required for the current versions.
`instaloader`, `requests`, `rich` and `pyfiglet` are pure Python, and
their compiled transitive pieces publish ARM64 wheels. If pip ever
attempts a source build on a phone, update the package index first
(`pkg upgrade` on Termux, `apt update` in NetHunter), recreate the
virtual environment, and retry. On Termux, a package the system
itself provides can be installed with `pkg install python-<name>`
and used by running the tool without the virtual environment.

## Verify the installation

Check that every dependency is importable by the Python that will run
the tool (this names the exact interpreter and any missing or
incompatible package):

```
python3 main.py --diagnostics
```

Always install with `python3 -m pip`, never a bare `pip`: a bare `pip`
can belong to a different Python, which leaves the tool unable to see
packages that appear installed.

Run the automated test suite (synthetic data only, no network):

```
python3 -m unittest discover -s tests -v
```

Check the version, then start the tool and press `99` to exit:

```
python3 main.py --version
```

```
python3 main.py
```

## Updating

```
git pull
```

```
python3 -m pip install -r requirements.txt --upgrade
```

Then verify again with `python3 main.py --diagnostics`.

## Uninstalling

The tool installs nothing outside its own folder and virtual
environment. To remove it, delete the project folder:

```
cd .. && rm -rf dark-ibrahim-insta-eye
```

Reports, snapshots and the session file live inside that folder
(`output/`, `config.json`, `session-<username>`), so deleting the
folder removes them too. Copy anything you want to keep first.

## Troubleshooting dependency messages

Run `python3 main.py --diagnostics` first: it names the exact
Python in use, the environment (Termux / NetHunter / Linux), the
architecture, and each dependency's real state.

| Diagnostics says | Meaning | Fix |
|---|---|---|
| `instaloader missing` | Not installed for this Python (often a bare `pip` installed it elsewhere) | Run the exact install command diagnostics prints, then start the tool with the same Python |
| `instaloader import_error` | Present but broken in this Python | Reinstall into this Python with the printed command |
| `instaloader version_mismatch` | Installed version outside the supported range | Run the printed command to install a supported version |
| `rich` / `pyfiglet` missing | Optional presentation packages only | The tool still runs with the plain-text interface; install to get the styled interface |
| `pip not found` | This Python has no pip | Install your platform's pip package (Termux: `pkg install python`; NetHunter/Debian: `apt install python3-pip python3-venv`), recreate `.venv`, retry |

Alternative start command (same tool, from the project folder):

```
python3 -m insta_eye
```

---

Developer: **DARK IBRAHIM** — https://github.com/darkibrahim193-tech —
Telegram @Hunter_1B4H14
