"""Meaningful error mapping and structured logging.

Instaloader/requests exceptions are translated into a category plus a
clear explanation. Rate limits are reported with guidance to wait;
the tool never evades rate limits or bypasses authentication,
CAPTCHA or checkpoint controls. Logs never contain passwords,
cookies or session secrets.
"""

from __future__ import annotations

import logging
import sys
from typing import Tuple

logger = logging.getLogger("insta_eye")


def setup_logging(level: str = "WARNING") -> None:
    """Configure structured logging to stderr at the given level."""
    numeric = getattr(logging, str(level).upper(), logging.WARNING)
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    )
    root = logging.getLogger("insta_eye")
    root.handlers = [handler]
    root.setLevel(numeric)
    root.propagate = False


# Exception class name -> (category, message). Matching by class name
# keeps this module importable without instaloader installed and makes
# the mapping unit-testable with synthetic exceptions.
_CLASS_MESSAGES = {
    "ProfileNotExistsException": (
        "not_found",
        "User not found - check the username spelling.",
    ),
    "QueryReturnedNotFoundException": (
        "not_found",
        "Instagram returned not found for this request.",
    ),
    "PrivateProfileNotFollowedException": (
        "private",
        "This account is private. Log in with an account that follows it.",
    ),
    "LoginRequiredException": (
        "login_required",
        "Instagram needs a login for this. Use option [7] first.",
    ),
    "QueryReturnedForbiddenException": (
        "forbidden",
        "Instagram refused this request (login or follow may be needed).",
    ),
    "TooManyRequestsException": (
        "rate_limited",
        "Rate limited by Instagram (429). Wait a while before trying again.",
    ),
    "BadCredentialsException": (
        "bad_credentials",
        "Wrong username or password.",
    ),
    "TwoFactorAuthRequiredException": (
        "two_factor",
        "This account needs a 2FA code from its authenticator app or SMS.",
    ),
    "ProfileHasNoPicsException": (
        "no_pictures",
        "This profile has no profile picture available.",
    ),
    "InvalidArgumentException": (
        "invalid_argument",
        "Invalid argument supplied to Instagram.",
    ),
    "ConnectionError": (
        "connection",
        "Connection failed - check your internet connection.",
    ),
    "ConnectTimeout": (
        "timeout",
        "Connection timed out - check your connection and try again.",
    ),
    "ReadTimeout": (
        "timeout",
        "The request timed out - try again in a moment.",
    ),
    "Timeout": (
        "timeout",
        "The request timed out - try again in a moment.",
    ),
}


def map_error(exc: BaseException) -> Tuple[str, str]:
    """Map an exception to ``(category, user_friendly_message)``."""
    text = str(exc)
    lowered = text.lower()
    if "checkpoint" in lowered or "challenge_required" in lowered or (
        "challenge" in lowered and "instagram" in lowered
    ):
        return (
            "checkpoint",
            "Instagram sent a security checkpoint. Open the Instagram app "
            "on the same connection, approve 'This was me', then try again. "
            "Never share your password or OTP with anyone.",
        )
    if "429" in text or "too many requests" in lowered or "rate limit" in lowered:
        return (
            "rate_limited",
            "Rate limited by Instagram (429). Wait a while before trying again.",
        )
    name = type(exc).__name__
    if name in _CLASS_MESSAGES:
        return _CLASS_MESSAGES[name]
    if name == "ConnectionException":
        if "401" in text or "login" in lowered:
            return (
                "session_expired",
                "The saved session is no longer valid. Log in again with "
                "option [7].",
            )
        return (
            "connection",
            "Instagram connection problem. Check your connection; if it "
            "continues, wait a while and try again.",
        )
    if name in ("LoginException", "AbortDownloadException"):
        return ("login_failed", f"Login problem: {text or name}")
    if isinstance(exc, (TimeoutError,)):
        return ("timeout", "The request timed out - try again in a moment.")
    if isinstance(exc, ConnectionError):
        return ("connection", "Connection failed - check your internet connection.")
    return ("error", f"Error: {text or name}")
