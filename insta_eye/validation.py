# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Input validation and safe path handling for INSTA EYE.

Every username is validated before it is used in a request or as a
filesystem path, and every output path is confined under a base
directory so path traversal is impossible.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import List, Optional, Tuple
from urllib.parse import urlparse

_USERNAME_CHARS = re.compile(r"^[A-Za-z0-9._]+$")

# Hosts accepted for a pasted profile URL. Anything else is rejected
# rather than guessed at, so look-alike hosts cannot slip through.
_INSTAGRAM_HOSTS = frozenset(
    {"instagram.com", "www.instagram.com", "m.instagram.com"}
)

# First path segments that are Instagram features, never usernames.
_RESERVED_PATHS = frozenset(
    {
        "about", "accounts", "api", "challenge", "developer", "direct",
        "explore", "legal", "p", "reel", "reels", "stories", "tv",
    }
)


def normalize_username(raw: Optional[str]) -> str:
    """Strip whitespace and a single leading ``@`` from user input."""
    if not raw or not isinstance(raw, str):
        return ""
    name = raw.strip()
    if name.startswith("@"):
        name = name[1:]
    return name.strip()


def validate_username(raw: Optional[str]) -> Tuple[bool, str, List[str]]:
    """Validate an Instagram username.

    Returns ``(is_valid, normalized_username, reasons)`` where
    ``reasons`` lists every rule the input breaks (empty when valid).
    Instagram format: 1-30 characters, letters, digits, dots and
    underscores, no leading/trailing dot, no consecutive dots.
    """
    name = normalize_username(raw)
    reasons: List[str] = []
    if not name:
        return False, name, ["username is empty"]
    if len(name) > 30:
        reasons.append("username is longer than 30 characters")
    if not _USERNAME_CHARS.match(name):
        reasons.append(
            "username may only contain letters, digits, dots and underscores"
        )
    if name.startswith("."):
        reasons.append("username must not start with a dot")
    if name.endswith("."):
        reasons.append("username must not end with a dot")
    if ".." in name:
        reasons.append("username must not contain consecutive dots")
    if "/" in name or "\\" in name or os.sep in name:
        reasons.append("username must not contain path separators")
    return (not reasons), name, reasons


def is_valid_username(raw: Optional[str]) -> bool:
    """Return True when ``raw`` is a valid Instagram username."""
    return validate_username(raw)[0]


def parse_profile_reference(raw: Optional[str]) -> Tuple[bool, str, List[str]]:
    """Parse a username, ``@username`` or Instagram profile URL.

    Returns ``(is_valid, canonical_username, reasons)``. Accepted:
    ``name``, ``@name``, ``instagram.com/name`` and
    ``https://www.instagram.com/name/`` (query string ignored).
    Rejected: other hosts, credentials or ports in the URL, feature
    paths such as ``/p/...`` or ``/reel/...``, extra path segments,
    percent-encoded or control characters, and anything that is not
    a valid username once extracted. The canonical username keeps
    the typed case; callers lowercase it for paths/comparison.
    """
    if not raw or not isinstance(raw, str):
        return False, "", ["username is empty"]
    text = raw.strip()
    if not text:
        return False, "", ["username is empty"]
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in text):
        return False, "", ["input contains control characters"]
    if len(text) > 300:
        return False, "", ["input is too long"]
    lowered = text.lower()
    looks_like_url = (
        "://" in text
        or lowered.startswith(("instagram.com/", "www.instagram.com/",
                                 "m.instagram.com/"))
    )
    if not looks_like_url:
        return validate_username(text)
    candidate = text if "://" in text else "https://" + text
    try:
        parsed = urlparse(candidate)
    except ValueError:
        return False, "", ["profile URL could not be parsed"]
    if parsed.scheme not in ("http", "https"):
        return False, "", ["profile URL must use http or https"]
    if parsed.username or parsed.password:
        return False, "", ["profile URL must not contain credentials"]
    try:
        port = parsed.port
    except ValueError:
        return False, "", ["profile URL has an invalid port"]
    if port is not None:
        return False, "", ["profile URL must not contain a port"]
    if (parsed.hostname or "").lower() not in _INSTAGRAM_HOSTS:
        return False, "", ["only instagram.com profile URLs are supported"]
    if "%" in parsed.path:
        return False, "", ["profile URL must not be percent-encoded"]
    segments = [seg for seg in parsed.path.split("/") if seg]
    if len(segments) != 1:
        return False, "", [
            "profile URL must look like instagram.com/<username>"
        ]
    name = segments[0]
    if name.lower() in _RESERVED_PATHS:
        return False, "", [
            f"instagram.com/{name.lower()} is not a profile page"
        ]
    return validate_username(name)


def confined_path(base: Path, *parts: str) -> Path:
    """Join ``parts`` under ``base``, refusing anything that escapes it.

    Raises ``ValueError`` if the resolved path would leave ``base``
    (for example through ``..`` segments or absolute paths).
    """
    base_resolved = Path(base).expanduser().resolve()
    candidate = base_resolved.joinpath(*parts).resolve()
    if candidate != base_resolved and base_resolved not in candidate.parents:
        raise ValueError(f"path escapes the output directory: {candidate}")
    return candidate


def user_output_dir(base: Path, username: str) -> Path:
    """Return (creating if needed) the confined output dir for a user."""
    valid, name, reasons = validate_username(username)
    if not valid:
        raise ValueError("invalid username: " + "; ".join(reasons))
    folder = confined_path(Path(base), name.lower())
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def parse_int(raw: Optional[str], default: int, minimum: int, maximum: int) -> int:
    """Parse an integer from user input, clamped to [minimum, maximum]."""
    try:
        value = int(str(raw).strip()) if raw and str(raw).strip() else default
    except (TypeError, ValueError):
        value = default
    return max(minimum, min(value, maximum))
