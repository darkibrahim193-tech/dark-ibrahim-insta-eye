"""Professional terminal dashboard: banner, menu, status, prompts.

Branding: DARK IBRAHIM red/cyan/yellow on black, lightweight for
Android terminals. All profile/user/error text is markup-escaped
before printing. Works on any terminal; rich degrades gracefully
when colour is unavailable.
"""

from __future__ import annotations

import os
from typing import Callable, List, Optional, Sequence, Tuple

from rich.console import Console
from rich.markup import escape
from rich.panel import Panel
from rich.table import Table

from . import GITHUB_URL, TELEGRAM_HANDLE, __author__, __version__
from .validation import validate_username

console = Console()

PROMPT = (
    "\033[1;31m┌─[\033[1;36mDARK IBRAHIM@InstaEye\033[1;31m]─[~]\n"
    "└──╼ $ \033[0m"
)

EYE_ART = r"""
      .-~~~~~~~~-.
     /  .-""-.   \
    |  /  (o)  \  |
    |  \_.--._/  |
     \   '--'   /
      '-______-'
"""

# (number, name, category)
MENU: List[Tuple[str, str, str]] = [
    ("1", "Profile Info Scraper", "OSINT"),
    ("2", "Download Profile Picture (HD)", "Downloader"),
    ("3", "Download Posts / Reels", "Downloader"),
    ("4", "Download Stories", "Downloader"),
    ("5", "Email / Phone Extractor", "OSINT"),
    ("6", "Followers / Following List", "OSINT"),
    ("7", "Login to Instagram", "Session"),
    ("8", "Advanced Profile Intelligence", "Intelligence"),
    ("9", "Followers / Following Intelligence", "Intelligence"),
    ("10", "Report History & Search", "Reports"),
    ("11", "Username Intelligence", "Intelligence"),
    ("12", "Public Information Analysis", "OSINT"),
    ("13", "Configuration Manager", "System"),
    ("99", "Exit Tool", "System"),
]


def clear_screen() -> None:
    """Clear the terminal with ANSI codes (no shelling out)."""
    print("\033[2J\033[H", end="")


def show_banner(logged_in_as: Optional[str] = None) -> None:
    """Print the INSTA EYE banner and status line."""
    clear_screen()
    try:
        import pyfiglet

        banner = pyfiglet.figlet_format("DARK IBRAHIM", font="small")
        console.print(f"[bold cyan]{escape(banner)}[/bold cyan]")
    except ImportError:
        console.print("[bold cyan]DARK IBRAHIM[/bold cyan]")
    console.print(f"[bold red]{escape(EYE_ART)}[/bold red]")
    console.print("[bold white]     Instagram OSINT & Scraper Suite[/bold white]")
    status = (
        f"[bold green]● Logged in as @{escape(logged_in_as)}[/bold green]"
        if logged_in_as
        else "[bold yellow]○ Not logged in[/bold yellow]"
    )
    console.print(
        Panel(
            f"[bold cyan]Version :[/bold cyan] v{__version__}    "
            f"[bold cyan]Author  :[/bold cyan] {__author__}\n"
            f"[bold cyan]GitHub  :[/bold cyan] {GITHUB_URL}\n"
            f"[bold cyan]Telegram:[/bold cyan] {TELEGRAM_HANDLE}\n"
            f"[bold cyan]Status  :[/bold cyan] {status}",
            border_style="cyan",
            title="[bold red]DARK IBRAHIM[/bold red]",
        )
    )


def show_menu() -> None:
    """Print the categorized, bordered menu table (phone-friendly)."""
    table = Table(
        title="[bold cyan]— INSTA EYE MAIN MENU —[/bold cyan]",
        show_header=True,
        header_style="bold white on red",
        border_style="cyan",
        expand=False,
        padding=(0, 1),
    )
    table.add_column("No.", style="bold yellow", width=5, justify="center")
    table.add_column("Module", style="bold white", no_wrap=True)
    current_category: Optional[str] = None
    for number, name, category in MENU:
        if category != current_category:
            table.add_row("", f"[bold cyan]── {category} ──[/bold cyan]")
            current_category = category
        table.add_row(number, name)
    console.print(table)


def info(message: str) -> None:
    console.print(f"[cyan][*] {escape(message)}[/cyan]")


def success(message: str) -> None:
    console.print(f"[green][+] {escape(message)}[/green]")


def warn(message: str) -> None:
    console.print(f"[yellow][!] {escape(message)}[/yellow]")


def error(message: str) -> None:
    console.print(f"[red][!] {escape(message)}[/red]")


def plain(message: str, style: str = "green") -> None:
    console.print(f"[{style}]{escape(message)}[/{style}]")


def ask_username(
    input_fn: Callable[[str], str] = input,
    label: str = "Enter target username (without @)",
) -> Optional[str]:
    """Prompt until a valid username is entered (empty cancels)."""
    while True:
        raw = input_fn(f"\n[?] {label}: ")
        if not raw.strip():
            error("No username entered.")
            return None
        valid, name, reasons = validate_username(raw)
        if valid:
            return name
        error("Invalid username: " + "; ".join(reasons))


def ask_choice(
    options: Sequence[str],
    input_fn: Callable[[str], str] = input,
    label: str = "Choose",
) -> Optional[str]:
    """Prompt for one of ``options``; empty input cancels."""
    prompt = "[?] {} ({}): ".format(label, "/".join(options))
    while True:
        raw = input_fn(prompt).strip()
        if not raw:
            return None
        if raw in options:
            return raw
        error(f"Invalid choice. Enter one of: {', '.join(options)}")


def show_key_values(title: str, rows: Sequence[Tuple[str, str]]) -> None:
    """Print a clean two-column result summary."""
    table = Table(
        title=f"[bold cyan]{escape(title)}[/bold cyan]",
        border_style="cyan",
        expand=False,
        padding=(0, 1),
    )
    table.add_column("Field", style="bold red", no_wrap=True)
    table.add_column("Value", style="bold white")
    for key, value in rows:
        table.add_row(escape(str(key)), escape(str(value)))
    console.print(table)
