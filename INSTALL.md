# Installation Guide — DARK IBRAHIM INSTA EYE v5.0.0

INSTA EYE is pure Python (3.9+) with lightweight dependencies, so it
runs on Android terminals, Kali NetHunter, Kali Linux, Arch Linux,
Debian/Ubuntu and any standard Linux terminal, on ARM64 and x86_64.

Dependencies (from `requirements.txt`):

```
instaloader>=4.13,<5
requests>=2.31,<3
rich>=13.7,<15
pyfiglet>=0.8,<2
```

## Kali NetHunter Rootless (ARM64)

Open the NetHunter terminal (Kali shell) and run:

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
pip install -r requirements.txt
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
pip install -r requirements.txt
```

```
python3 main.py
```

Termux notes:

- Use `pkg` for system packages; pip installs the Python dependencies.
- If a package build is slow on your device, update first with
  `pkg upgrade` and retry the pip install.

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
pip install -r requirements.txt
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
pip install -r requirements.txt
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
pip install -r requirements.txt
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
5. Install dependencies: `pip install -r requirements.txt`
6. Run the tool: `python3 main.py`

## Verify the installation

Run the automated test suite (synthetic data only, no network):

```
python3 -m unittest discover -s tests -v
```

Then start the tool and press `99` to exit:

```
python3 main.py
```

## Updating

```
git pull
```

```
pip install -r requirements.txt --upgrade
```

---

Developer: **DARK IBRAHIM** — https://github.com/darkibrahim193-tech —
Telegram @Hunter_1B4H14
