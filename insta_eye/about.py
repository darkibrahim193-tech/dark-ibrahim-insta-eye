# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Centralized developer profile and About content for INSTA EYE.

This module is the single source of truth for the developer
identity and every official link shown by the About screen
(menu 14) and the documentation. Update a link here and every
surface follows. Only verified owner accounts are listed; an
account with no verified owner evidence is reported as not
listed instead of linking a guessed or third-party profile.
"""

from __future__ import annotations

import webbrowser
from dataclasses import dataclass
from typing import Callable, List, Optional, Sequence, Tuple
from urllib.parse import urlparse

from . import __version__
from .ownership import ownership_lines

DEVELOPER_NAME = "DARK IBRAHIM"
DEVELOPER_TITLE = "Cyber Security Researcher & Tools Developer"
SLOGAN = "WE DEFEND, NOT DESTROY."
PROJECT_NAME = "INSTA EYE"
PROJECT_TAGLINE = "Instagram OSINT & Scraper Suite"
LICENSE_NAME = "Free Personal Use, Source-Available Proprietary"
LICENSE_COPYRIGHT = "Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved."
# Owner-supplied brand artwork, installed exactly as supplied.
# The terminal shows text branding; this asset serves the
# project pages and documentation.
LOGO_ASSET = "assets/dark-ibrahim-copyright-logo.png"

# Owner-supplied 2026-12-27; the share/tracking query parameter
# from the supplied link is stripped and never published.
INSTAGRAM_STATUS = "Developer personal Instagram: @darkibrahim20"
# Owner-supplied 2026-12-27 (tiktok.com/@bughunter82).
TIKTOK_STATUS = "Developer TikTok: @bughunter82"


@dataclass(frozen=True)
class ProfileLink:
    """One verified official link with an unambiguous label."""

    group: str
    label: str
    handle: str
    url: str


PROFILE_LINKS: Tuple[ProfileLink, ...] = (
    ProfileLink(
        "GitHub Accounts",
        "GitHub - DARK IBRAHIM",
        "darkibrahim193-tech",
        "https://github.com/darkibrahim193-tech",
    ),
    ProfileLink(
        "GitHub Accounts",
        "GitHub - IBRAHIM WEB STUDIO",
        "ibrahim-web-studio",
        "https://github.com/ibrahim-web-studio",
    ),
    ProfileLink(
        "Official Websites",
        "Website - DARK IBRAHIM",
        "darkibrahim193-tech.github.io",
        "https://darkibrahim193-tech.github.io/",
    ),
    ProfileLink(
        "Official Websites",
        "Website - IBRAHIM WEB STUDIO",
        "ibrahim-web-studio.github.io",
        "https://ibrahim-web-studio.github.io/",
    ),
    ProfileLink(
        "Facebook Profile",
        "Facebook - DARK IBRAHIM (personal profile)",
        "DARK IBRAHIM",
        "https://www.facebook.com/profile.php?id=61597188071401",
    ),
    ProfileLink(
        "Personal Telegram",
        "Telegram - DARK IBRAHIM (personal user account)",
        "@Hunter_1B4H14",
        "https://t.me/Hunter_1B4H14",
    ),
    ProfileLink(
        "Instagram Profiles",
        "Instagram - DARK IBRAHIM (personal profile)",
        "@darkibrahim20",
        "https://www.instagram.com/darkibrahim20/",
    ),
    ProfileLink(
        "Telegram Channels & Group",
        "Telegram Channel - Dark Hunter",
        "@Darkhunterhex",
        "https://t.me/Darkhunterhex",
    ),
    ProfileLink(
        "TikTok Profile",
        "TikTok - DARK IBRAHIM",
        "@bughunter82",
        "https://www.tiktok.com/@bughunter82",
    ),
    ProfileLink(
        "Telegram Channels & Group",
        "Telegram Group - Dark Sovereign",
        "@DarkSovereign1",
        "https://t.me/DarkSovereign1",
    ),
)

_ALLOWED_HOSTS = frozenset(
    {
        "github.com",
        "darkibrahim193-tech.github.io",
        "ibrahim-web-studio.github.io",
        "www.facebook.com",
        "www.instagram.com",
        "www.tiktok.com",
        "t.me",
    }
)


def validate_profile_url(url: str) -> bool:
    """True only for an https URL on an approved official host.

    Credentials embedded in a URL, non-https schemes and any
    other host are refused, so a tampered profile entry can
    never send the user somewhere unexpected.
    """
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    if parsed.scheme != "https" or parsed.hostname not in _ALLOWED_HOSTS:
        return False
    if parsed.username or parsed.password or parsed.fragment:
        return False
    return bool(parsed.path)


def open_profile_link(
    link: ProfileLink,
    opener: Optional[Callable[[str], bool]] = None,
) -> bool:
    """Open one verified link in the system browser.

    Returns False (never raises) when the URL fails validation
    or no browser can be started, so the caller can show the
    plain URL for manual copying instead.
    """
    if not validate_profile_url(link.url):
        return False
    open_fn = opener if opener is not None else webbrowser.open
    try:
        return bool(open_fn(link.url))
    except Exception:  # noqa: BLE001 - browser launch must not crash
        return False


def _link_lines(group: str) -> List[str]:
    lines: List[str] = []
    for link in PROFILE_LINKS:
        if link.group == group:
            lines.append(f"{link.label}")
            lines.append(f"  {link.handle}")
            lines.append(f"  {link.url}")
    return lines


def about_sections() -> List[Tuple[str, List[str]]]:
    """All About sections in display order (title, plain lines)."""
    return [
        (
            "Developer Profile",
            [
                DEVELOPER_NAME,
                DEVELOPER_TITLE,
                SLOGAN,
                f"Developer of {PROJECT_NAME} v{__version__}.",
            ],
        ),
        (
            "About INSTA EYE",
            [
                f"{PROJECT_NAME} - {PROJECT_TAGLINE}.",
                "A professional terminal suite for public-profile",
                "analysis, media download, follow-list intelligence,",
                "username intelligence and structured reporting,",
                "built for Android terminals and Linux.",
            ],
        ),
        (
            "Developer Information",
            [
                f"Name    : {DEVELOPER_NAME}",
                f"Title   : {DEVELOPER_TITLE}",
                f"Slogan  : {SLOGAN}",
                f"Project : {PROJECT_NAME} v{__version__}",
                f"License : {LICENSE_NAME}",
            ],
        ),
        ("GitHub Accounts", _link_lines("GitHub Accounts")),
        ("Official Websites", _link_lines("Official Websites")),
        ("Facebook Profile", _link_lines("Facebook Profile")),
        (
            "Personal Telegram",
            _link_lines("Personal Telegram")
            + ["Personal user account - not a channel."],
        ),
        (
            "Telegram Channels & Group",
            _link_lines("Telegram Channels & Group"),
        ),
        (
            "Instagram Profiles",
            _link_lines("Instagram Profiles")
            + [
                "INSTA EYE is the software; this is the",
                "developer's personal Instagram account.",
            ],
        ),
        ("TikTok Profile", _link_lines("TikTok Profile")),
        (
            "Technology Stack",
            [
                "Python 3.9+ (pure Python, ARM64 and x86_64)",
                "instaloader - Instagram data access",
                "requests - HTTPS downloads",
                "rich - terminal interface",
                "Termux, Kali NetHunter, Kali and Arch terminals",
            ],
        ),
        (
            "Security & Privacy",
            [
                "Local-first: reports, snapshots and sessions stay",
                "on your device. No telemetry, no visitor tracking,",
                "no hidden data transmission. Passwords are entered",
                "hidden and never stored or logged; saved sessions",
                "are owner-only files.",
            ],
        ),
        (
            "Responsible OSINT",
            [
                "Authorized use only: public profiles, or accounts",
                "you own or are authorized to access, for lawful",
                "research. Respect Instagram access restrictions",
                "and other people's privacy.",
            ],
        ),
        (
            "Legal Disclaimer",
            [
                "This software is provided for lawful, authorized",
                "research and education. You are responsible for",
                "how you use it and for complying with applicable",
                "law and platform terms.",
            ],
        ),
        (
            "License & Credits",
            [
                f"{LICENSE_NAME} License",
                LICENSE_COPYRIGHT,
                "Free for personal, non-commercial use.",
                "Commercial use, redistribution,",
                "republishing, distributing modified",
                "versions and rebranding require prior",
                "written permission from DARK IBRAHIM.",
                "Do not claim the source code as your own.",
                "See the LICENSE file for full terms.",
                *ownership_lines(),
                f"Developed by {DEVELOPER_NAME}.",
                "Acknowledgements: the open-source Python and",
                "terminal communities behind the libraries above.",
            ],
        ),
    ]


def section_groups() -> List[Tuple[str, Sequence[str]]]:
    """About navigation pages: (menu label, section titles)."""
    return [
        (
            "Developer & project",
            ("Developer Profile", "About INSTA EYE",
             "Developer Information"),
        ),
        (
            "GitHub & websites",
            ("GitHub Accounts", "Official Websites"),
        ),
        (
            "Social links",
            ("Facebook Profile", "Personal Telegram",
             "Telegram Channels & Group", "Instagram Profiles",
             "TikTok Profile"),
        ),
        (
            "Technology, security & license",
            ("Technology Stack", "Security & Privacy",
             "Responsible OSINT", "Legal Disclaimer",
             "License & Credits"),
        ),
    ]
