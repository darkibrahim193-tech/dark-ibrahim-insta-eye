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

_USERNAME_CHARS = re.compile(r"^[A-Za-z0-9._]+$")


def normalize_username(raw: Optional[str]) -> str:
    """Strip whitespace and a single leading ``@`` from user input."""
    if not raw:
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
