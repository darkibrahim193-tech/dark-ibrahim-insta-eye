# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Premium terminal interface for DARK IBRAHIM INSTA EYE.

Design system (Phase 6): matte-black terminal, blood-red borders,
cyan labels, yellow menu numbers, white/soft-gray text and restrained
status colours - the owner's ISF menu identity. Every status carries
an icon *and* a text label, never colour alone. All untrusted text
(profile bios, names, server errors) is terminal-sanitized and
markup-escaped before printing. Rich is used when available; a
plain-text fallback with the same layout serves terminals without it.
Layout width is read at render time, so resizing and narrow Android
screens (40 columns) stay readable with every menu number visible.
"""

from __future__ import annotations

import importlib.util
import os
import re
import shutil
import sys
import textwrap
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from . import GITHUB_URL, TELEGRAM_HANDLE, __author__, __version__
from .validation import parse_profile_reference

try:
    from rich.console import Console
    from rich.markup import escape
    from rich.panel import Panel
    from rich.table import Table

    RICH_AVAILABLE = True
except ImportError:  # rich is optional at runtime; plain text fallback
    RICH_AVAILABLE = False

    def escape(text: str, _escape: object = None) -> str:  # type: ignore[misc]
        return str(text).replace("[", "\\[")

    _MARKUP_RE = re.compile(r"\[/?[a-zA-Z0-9_ #]+\]")

    def _strip_markup(text: str) -> str:
        return _MARKUP_RE.sub("", str(text).replace("\\[", "\x00")).replace(
            "\x00", "["
        )

    class Panel:  # type: ignore[no-redef]
        """Minimal plain-text stand-in for rich.panel.Panel."""

        def __init__(
            self,
            text: str,
            border_style: str = "",
            title: str = "",
            width: Optional[int] = None,
        ):
            self.text = text
            self.title = title
            self.width = width

        def render(self) -> str:
            raw_lines = _strip_markup(self.text).splitlines()
            title = _strip_markup(self.title)
            term = self.width or shutil.get_terminal_size((80, 24)).columns
            inner = max(16, term - 4)
            lines: List[str] = []
            for line in raw_lines:
                lines.extend(
                    textwrap.wrap(
                        line,
                        width=inner,
                        break_long_words=True,
                        break_on_hyphens=False,
                    )
                    or [""]
                )
            width = max([len(line) for line in lines] + [len(title), 10])
            width = min(width, inner)
            top = "+" + "-" * (width + 2) + "+"
            if title:
                label = f" {title[: max(0, width - 2)]} "
                top = "+" + label + "-" * max(0, width + 2 - len(label)) + "+"
            body = [f"| {line:<{width}} |" for line in lines]
            return "\n".join([top, *body, "+" + "-" * (width + 2) + "+"])

    class Table:  # type: ignore[no-redef]
        """Plain-text table that wraps values to the terminal width."""

        def __init__(self, title: str = "", width: Optional[int] = None, **_kw: Any):
            self.title = title
            self.width = width
            self.columns: List[str] = []
            self.rows: List[Tuple[str, ...]] = []

        def add_column(self, header: str = "", **_kwargs: Any) -> None:
            self.columns.append(header)

        def add_row(self, *cells: str) -> None:
            self.rows.append(tuple(str(cell) for cell in cells))

        def render(self) -> str:
            term = self.width or shutil.get_terminal_size((80, 24)).columns
            lines: List[str] = []
            if self.title:
                lines.extend(
                    textwrap.wrap(_strip_markup(self.title), width=max(16, term))
                    or [""]
                )
            rows = [
                tuple(_strip_markup(cell) for cell in row) for row in self.rows
            ]
            if rows and len(rows[0]) == 2:
                label_w = min(
                    max(len(row[0]) for row in rows), max(10, term // 3)
                )
                value_w = max(10, term - label_w - 3)
                for label, value in rows:
                    wrapped = textwrap.wrap(
                        value,
                        width=value_w,
                        break_long_words=True,
                        break_on_hyphens=False,
                    ) or [""]
                    lines.append(f"{label[:label_w]:<{label_w}} | {wrapped[0]}")
                    for extra in wrapped[1:]:
                        lines.append(f"{'':<{label_w}} | {extra}")
            else:
                for row in rows:
                    lines.extend(
                        textwrap.wrap(
                            " | ".join(row),
                            width=max(16, term),
                            break_long_words=True,
                            break_on_hyphens=False,
                        )
                        or [""]
                    )
            return "\n".join(lines)

    class Console:  # type: ignore[no-redef]
        """Minimal plain-text stand-in for rich.console.Console."""

        def __init__(
            self,
            file: Any = None,
            width: Optional[int] = None,
            no_color: bool = True,
            **_kwargs: Any,
        ):
            self.file = file
            self.width = width
            self.no_color = no_color

        def print(self, *objects: Any, **_kwargs: Any) -> None:
            out = self.file or sys.stdout
            width = self.width or shutil.get_terminal_size((80, 24)).columns
            for obj in objects:
                if hasattr(obj, "render"):
                    print(obj.render(), file=out)
                else:
                    # Plain fallback wraps like Rich so status and
                    # hint lines fit narrow phone terminals.
                    for line in _strip_markup(str(obj)).splitlines() or [""]:
                        wrapped = textwrap.wrap(
                            line,
                            width=max(16, width),
                            break_long_words=True,
                            break_on_hyphens=False,
                        ) or [""]
                        for part in wrapped:
                            print(part, file=out)


console = Console()

# ---------------------------------------------------------------------------
# Design tokens (single source of truth for every screen)
# ---------------------------------------------------------------------------
TOKENS: Dict[str, str] = {
    "border": "red",            # blood-red panel/menu borders
    "accent": "bold cyan",      # labels and headings
    "number": "bold yellow",    # menu numbers
    "text": "white",            # primary text
    "muted": "grey70",          # secondary text / hints
    "success": "green",
    "warning": "yellow",
    "error": "bold red",
    "info": "cyan",
    "restricted": "magenta",
    "header": "bold white on dark_red",
}

# Status states: (icon, label, token). Icon + label, never colour only.
STATUS_STATES: Dict[str, Tuple[str, str, str]] = {
    "success": ("[+]", "SUCCESS", "success"),
    "warning": ("[!]", "WARNING", "warning"),
    "error": ("[x]", "ERROR", "error"),
    "info": ("[*]", "INFO", "info"),
    "restricted": ("[#]", "RESTRICTED", "restricted"),
    "login_required": ("[#]", "LOGIN REQUIRED", "restricted"),
    "rate_limited": ("[!]", "RATE LIMITED", "warning"),
    "no_results": ("[o]", "NO RESULTS", "muted"),
    "cancelled": ("[-]", "CANCELLED", "muted"),
    "loading": ("[>]", "WORKING", "info"),
}

# Untrusted display text (bios, full names, captions, server error
# text) must never drive the terminal: strip ANSI/OSC escape
# sequences, other control characters and bidi overrides before
# anything is printed. Newlines/tabs in bios stay readable.
_ANSI_RE = re.compile(
    r"\x1b\[[0-9;?]*[ -/]*[@-~]"          # CSI sequences
    r"|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)"  # OSC (hyperlinks, titles)
    r"|\x1b[@-Z\\-_]"                     # other Fe escapes
)
_CONTROL_DISPLAY_RE = re.compile(
    "[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u202a-\u202e\u2066-\u2069\ufeff]"
)


def sanitize_terminal_text(text: object) -> str:
    """Strip terminal escape/control sequences from untrusted text."""
    cleaned = _ANSI_RE.sub("", str(text))
    return _CONTROL_DISPLAY_RE.sub("", cleaned)


def _safe(text: object) -> str:
    """Sanitize then markup-escape untrusted text for display."""
    return escape(sanitize_terminal_text(text))


def no_color() -> bool:
    """True when the NO_COLOR convention asks for plain output."""
    return "NO_COLOR" in os.environ


def terminal_width() -> int:
    """Current terminal width, read fresh at every render."""
    return max(30, shutil.get_terminal_size((80, 24)).columns)


def _sync_console() -> Any:
    """Keep the shared console matched to the live terminal.

    Width and colour are refreshed at render time (resize-safe,
    NO_COLOR respected). A console redirected to a capture file
    keeps the width it was created with.
    """
    try:
        target = getattr(console, "file", None)
        if target is None or target is sys.stdout:
            console.width = terminal_width()
            if RICH_AVAILABLE:
                console.no_color = no_color() or not sys.stdout.isatty()
    except Exception:  # noqa: BLE001 - rendering must never crash the tool
        pass
    return console


def _width() -> int:
    """Effective render width (captured console width wins)."""
    width = getattr(console, "width", None)
    if isinstance(width, int) and width > 0:
        return max(30, width)
    return terminal_width()


def _prompt_text() -> str:
    if sys.stdout.isatty() and not no_color():
        return (
            "\033[1;31m┌─[\033[1;36mDARK IBRAHIM@InstaEye\033[1;31m]─[~]\n"
            "└──╼ $ \033[0m"
        )
    return "DARK IBRAHIM@InstaEye $ "


# Backwards-compatible name; refreshed by run() via refresh_prompt().
PROMPT = _prompt_text()


def refresh_prompt() -> str:
    """Recompute the prompt for current colour/TTY state."""
    global PROMPT
    PROMPT = _prompt_text()
    return PROMPT


_STYLES = {"green", "cyan", "yellow", "red", "white", "magenta",
           "blue", "grey70"}

# Owner-directed eye art: larger, detailed and perfectly
# left-right mirror-symmetric (39 columns, centred iris/pupil),
# printed in bold yellow below the red banner.
EYE_ART = (
    "         ╭───────────────────╮\n"
    "     ╭───╯                   ╰───╮\n"
    "  ╭─╯         ╭─────────╮         ╰─╮\n"
    " <           ╱  ╭─────╮  ╲           >\n"
    "<            │ │  (●)  │ │            >\n"
    " <           ╲  ╰─────╯  ╱           >\n"
    "  ╰─╮         ╰─────────╯         ╭─╯\n"
    "     ╰───╮                   ╭───╯\n"
    "         ╰───────────────────╯"
)

SLOGAN = "WE DEFEND, NOT DESTROY."

# Dashboard banner (owner-directed): big straight block letters
# on an exact grid (R leg and Y stem vertical/aligned), red.
# 37 columns wide, fits 40-column phones without cropping.
# The developer credit everywhere else remains DARK IBRAHIM.
BANNER_TEXT = "DARK EYE"
BANNER_ART = (
    "███   ██  ███  █  █    ████ █  █ ████\n"
    "█  █ █  █ █  █ █ █     █    █  █ █\n"
    "█  █ ████ ███  ██      ███   ██  ███\n"
    "█  █ █  █ █ █  █ █     █     ██  █\n"
    "███  █  █ █ █  █  █    ████  ██  ████"
)

# (number, name, category) - numbers and features are unchanged;
# categories are contiguous groups in numeric order so no heading
# ever repeats while scanning the menu on a phone.
MENU: List[Tuple[str, str, str]] = [
    ("1", "Profile Info Scraper", "PROFILE ANALYSIS"),
    ("2", "Download Profile Picture (HD)", "MEDIA DOWNLOADER"),
    ("3", "Download Posts / Reels", "MEDIA DOWNLOADER"),
    ("4", "Download Stories", "MEDIA DOWNLOADER"),
    ("5", "Public Contact Analyzer", "CONTACT & FOLLOW LISTS"),
    ("6", "Followers / Following List", "CONTACT & FOLLOW LISTS"),
    ("7", "Login to Instagram", "SESSION"),
    ("8", "Advanced Profile Intelligence", "INTELLIGENCE"),
    ("9", "Followers / Following Intelligence", "INTELLIGENCE"),
    ("10", "Report History & Search", "REPORTS & ANALYSIS"),
    ("11", "Username Intelligence", "REPORTS & ANALYSIS"),
    ("12", "Public Information Analysis", "REPORTS & ANALYSIS"),
    ("13", "Configuration Manager", "SETTINGS"),
    ("14", "About & Developer", "SETTINGS"),
    ("99", "Exit Tool", "SETTINGS"),
]

# One-line role guide for the three analysis modules users mix
# up most. Numbers and names above are unchanged; this only
# explains which module does what, under the menu table.
MODULE_ROLE_GUIDE: Tuple[str, ...] = (
    "Module guide:",
    "[5] publicly listed contacts + links from a profile",
    "[8] profile analyze / compare / snapshots",
    "[12] full public-text analysis (profile or pasted text)",
)

_DEPENDENCIES = ("instaloader", "requests", "rich", "pyfiglet")


def dependency_summary() -> str:
    """Cheap real dependency state (find_spec only, no imports)."""
    ready: List[str] = []
    missing: List[str] = []
    for name in _DEPENDENCIES:
        try:
            found = importlib.util.find_spec(name) is not None
        except (ImportError, ValueError):
            found = False
        (ready if found else missing).append(name)
    if not missing:
        return f"{len(ready)}/{len(_DEPENDENCIES)} ready"
    return (
        f"{len(ready)}/{len(_DEPENDENCIES)} ready "
        f"(missing: {', '.join(missing)} - run --diagnostics)"
    )


def clear_screen() -> None:
    """Clear the terminal with ANSI codes (no shelling out)."""
    if sys.stdout.isatty() and not no_color():
        print("\033[2J\033[H", end="")


def _panel(title: str, body: str) -> Any:
    width = min(_width(), 100)
    if RICH_AVAILABLE:
        return Panel(
            body,
            border_style=TOKENS["border"],
            title=title,
            width=width,
            padding=(0, 1),
        )
    return Panel(body, border_style=TOKENS["border"], title=title, width=width)


def show_banner(
    logged_in_as: Optional[str] = None,
    session_detail: Optional[str] = None,
) -> None:
    """Print the INSTA EYE dashboard header and real status.

    ``session_detail`` is the session manager's one-line status
    (logged in with session age, saved-but-unverified session, or
    not logged in); it is sanitized like all other display text.
    """
    _sync_console()
    clear_screen()
    width = _width()
    # Big straight red banner (37 columns); plain text only on
    # terminals too narrow for the art.
    if width >= 37:
        console.print(f"[bold red]{escape(BANNER_ART)}[/bold red]")
    else:
        console.print(f"[bold red]{BANNER_TEXT}[/bold red]")
    if width >= 39:
        console.print(f"[bold yellow]{escape(EYE_ART)}[/bold yellow]")
    console.print("[bold white]INSTA EYE[/bold white]")
    console.print("[grey70]Instagram OSINT & Scraper Suite[/grey70]")
    console.print(f"[bold red]{SLOGAN}[/bold red]")
    if session_detail:
        icon = "\\[+]" if logged_in_as else "\\[o]"
        colour = "green" if logged_in_as else "yellow"
        status = f"[{colour}]{icon} {_safe(session_detail)}[/{colour}]"
    elif logged_in_as:
        status = (
            f"[green]\\[+] Logged in as @{_safe(logged_in_as)}[/green]"
        )
    else:
        status = "[yellow]\\[o] Not logged in[/yellow] [grey70](option 7)[/grey70]"
    label = TOKENS["accent"]
    github = GITHUB_URL if width >= 56 else GITHUB_URL.replace("https://", "")
    body = (
        f"[{label}]Version     :[/{label}] v{__version__}\n"
        f"[{label}]Developer   :[/{label}] {__author__}\n"
        f"[{label}]GitHub      :[/{label}] {github}\n"
        f"[{label}]Telegram    :[/{label}] {TELEGRAM_HANDLE}\n"
        f"[{label}]Session     :[/{label}] {status}\n"
        f"[{label}]Dependencies:[/{label}] {_safe(dependency_summary())}\n"
        f"[grey70]Choose a number below. 99 exits. "
        f"Blank input cancels a prompt.[/grey70]"
    )
    console.print(_panel("[bold red]INSTA EYE[/bold red]", body))


def show_menu() -> None:
    """Print the categorized menu; every number visible at 40 cols."""
    _sync_console()
    width = min(_width(), 72)
    if RICH_AVAILABLE:
        table = Table(
            title="[bold cyan]INSTA EYE MAIN MENU[/bold cyan]",
            show_header=True,
            header_style=TOKENS["header"],
            border_style=TOKENS["border"],
            expand=False,
            width=width,
            padding=(0, 1),
        )
    else:
        table = Table(
            title="INSTA EYE MAIN MENU", width=width
        )
    table.add_column("No.", style=TOKENS["number"], width=5, justify="center")
    table.add_column("Module", style=TOKENS["text"])
    current_category: Optional[str] = None
    for number, name, category in MENU:
        if category != current_category:
            table.add_row("", f"[bold cyan]{category}[/bold cyan]")
            current_category = category
        table.add_row(number, name)
    console.print(table)
    for line in MODULE_ROLE_GUIDE:
        for wrapped in textwrap.wrap(line, width=max(16, width)):
            console.print(f"[grey70]{_safe(wrapped)}[/grey70]")


def show_about_section(title: str, lines: Sequence[str]) -> None:
    """One About section panel; wraps safely at 40 columns.

    Long URLs wrap inside the panel instead of overflowing a
    narrow Android terminal; the open-link action in the About
    screen always uses the exact stored URL.
    """
    _sync_console()
    width = min(_width(), 72)
    inner = max(16, width - 4)
    wrapped: List[str] = []
    for line in lines:
        wrapped.extend(
            textwrap.wrap(
                sanitize_terminal_text(line),
                width=inner,
                break_long_words=True,
                break_on_hyphens=False,
            )
            or [""]
        )
    body = "\n".join(f"[white]{_safe(line)}[/white]" for line in wrapped)
    console.print(
        _panel(f"[bold cyan]{_safe(title)}[/bold cyan]", body)
    )


def status_line(state: str, message: str) -> None:
    """One consistent status line: icon + label + message."""
    _sync_console()
    icon, label, token = STATUS_STATES.get(state, STATUS_STATES["info"])
    style = TOKENS[token]
    console.print(f"[{style}]{escape(icon)} {label}: {_safe(message)}[/{style}]")


def info(message: str) -> None:
    status_line("info", message)


def success(message: str) -> None:
    status_line("success", message)


def warn(message: str) -> None:
    status_line("warning", message)


def error(message: str) -> None:
    status_line("error", message)


def empty_state(message: str, hint: str = "") -> None:
    """Consistent no-results presentation with a next step."""
    status_line("no_results", message)
    if hint:
        console.print(f"[grey70]  {_safe(hint)}[/grey70]")


def plain(message: str, style: str = "green") -> None:
    _sync_console()
    safe_style = style if style in _STYLES else "green"
    console.print(f"[{safe_style}]{_safe(message)}[/{safe_style}]")


def progress_line(done: int, total: Optional[int], label: str = "Downloaded") -> None:
    """Measurable progress only; no invented percentages."""
    if total:
        percent = min(100, int(done * 100 / total))
        info(f"{label} {percent}% ({done // 1024} KB of {total // 1024} KB)")
    else:
        info(f"{label} {done // 1024} KB so far")


def ask_username(
    input_fn: Callable[[str], str] = input,
    label: str = "Enter username, @username or profile URL",
) -> Optional[str]:
    """Prompt until a valid username is entered (empty cancels).

    A pasted Instagram profile URL is accepted and reduced to its
    canonical username; feature URLs (posts, reels, stories) and
    other hosts are rejected with a clear reason.
    """
    _sync_console()
    console.print(
        "[grey70]Accepted: username, @username or "
        "instagram.com/username - blank cancels.[/grey70]"
    )
    while True:
        raw = input_fn(f"\n[?] {label}: ")
        if not raw.strip():
            status_line("cancelled", "No username entered.")
            return None
        valid, name, reasons = parse_profile_reference(raw)
        if valid:
            return name
        code = (
            "IE-1002"
            if any("URL" in reason or "instagram.com" in reason
                   for reason in reasons)
            else "IE-1001"
        )
        error(f"[{code}] Invalid username: " + "; ".join(reasons) +
              ". Try a username or profile URL, or blank to cancel.")


def ask_choice(
    options: Sequence[str],
    input_fn: Callable[[str], str] = input,
    label: str = "Choose",
) -> Optional[str]:
    """Prompt for one of ``options``; empty input cancels."""
    prompt = "[?] {} ({}; blank cancels): ".format(label, "/".join(options))
    while True:
        raw = input_fn(prompt).strip()
        if not raw:
            status_line("cancelled", "No choice entered.")
            return None
        if len(raw) <= 2 and raw.isdecimal():
            # Any script's decimal digits count, so a phone
            # keyboard in another language still works.
            raw = str(int(raw))
        if raw in options:
            return raw
        error(f"[IE-1003] Invalid choice. Enter one of: {', '.join(options)}")


def show_key_values(
    title: str,
    rows: Sequence[Tuple[str, str]],
    subtitle: str = "",
) -> None:
    """Print a clean two-column result summary.

    Availability wording in values (for example "Unavailable
    (login required ...)") is preserved verbatim so restricted
    data never looks collected. An optional subtitle carries
    source/timestamp context.
    """
    _sync_console()
    width = min(_width(), 88)
    if RICH_AVAILABLE:
        table = Table(
            title=f"[bold cyan]{_safe(title)}[/bold cyan]",
            caption=f"[grey70]{_safe(subtitle)}[/grey70]" if subtitle else None,
            border_style=TOKENS["border"],
            expand=False,
            width=width,
            padding=(0, 1),
        )
    else:
        table = Table(title=title, width=width)
    table.add_column("Field", style=TOKENS["accent"])
    table.add_column("Value", style=TOKENS["text"])
    for key, value in rows:
        table.add_row(_safe(key), _safe(value))
    console.print(table)
    if subtitle and not RICH_AVAILABLE:
        for line in textwrap.wrap(
            sanitize_terminal_text(subtitle), width=max(16, width)
        ):
            console.print(_safe(line))


# Read-only grouped settings view: (group, [(key, explanation), ...]).
# Only real Config fields appear; nothing is invented and viewing
# never changes a value.
SETTINGS_GROUPS: List[Tuple[str, List[Tuple[str, str]]]] = [
    ("Output", [
        ("report_dir", "folder for reports and downloads"),
        ("snapshot_retention", "profile snapshots kept per user"),
    ]),
    ("Download", [
        ("posts_limit", "default posts per download (max 50)"),
        ("download_timeout", "download timeout in seconds"),
        ("download_retries", "retries for temporary failures"),
        (
            "keep_original_filename",
            "keep the picture URL filename (true/false)",
        ),
    ]),
    ("Collection", [
        ("follower_cap", "max followers/following entries per list"),
        ("captions_scan_limit", "captions scanned by module 5"),
    ]),
    ("Session & Logging", [
        ("session_dir", "folder holding the saved session file"),
        ("log_level", "DEBUG, INFO, WARNING or ERROR"),
    ]),
]


def show_settings(
    values: Dict[str, Any],
    details: Optional[Dict[str, str]] = None,
) -> None:
    """Grouped, explained, read-only view of real config values.

    ``details`` optionally adds a per-setting note (resolved folder,
    environment override in force) after the explanation.
    """
    details = details or {}
    for group, fields in SETTINGS_GROUPS:
        rows = []
        for key, explanation in fields:
            if key not in values:
                continue
            text = f"{values.get(key)}  ({explanation})"
            if details.get(key):
                text += f"  [{details[key]}]"
            rows.append((key, text))
        if rows:
            show_key_values(f"Settings - {group}", rows)
