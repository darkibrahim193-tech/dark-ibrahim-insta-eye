# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Meaningful error mapping and structured logging.

Instaloader/requests exceptions are translated into a category plus a
clear explanation. Rate limits are reported with guidance to wait;
the tool never evades rate limits or bypasses authentication,
CAPTCHA or checkpoint controls. Logs never contain passwords,
cookies or session secrets.
"""

from __future__ import annotations

import errno
import logging
import re
import sys
from dataclasses import dataclass
from typing import Dict, Tuple

logger = logging.getLogger("insta_eye")

_SENSITIVE_KEYS = (
    r"password|passwd|pwd|token|access_token|refresh_token|cookie|"
    r"sessionid|session_id|session|otp|authorization|secret|"
    r"api[_-]?key|csrf[_-]?token|csrftoken"
)
# key[:=]value, "key": "value", key is value, key value (quoted)
_SENSITIVE_RE = re.compile(
    r"(?i)([\"']?\b(?:" + _SENSITIVE_KEYS + r")\b[\"']?)"
    r"(\s*(?:[:=]|\bis\b)\s*)"
    r"(\"[^\"]*\"|'[^']*'|(?!\[redacted\])[^\s,;\]}]+)"
)
_COOKIE_HEADER_RE = re.compile(r"(?i)\b(cookie|set-cookie)(\s*:\s*).+")
_AUTH_SCHEME_RE = re.compile(r"(?i)\b(Bearer|Basic)\s+\S+")
_URL_CREDENTIALS_RE = re.compile(r"(?i)\b([a-z][a-z0-9+.-]*://)[^/@\s:]+:[^/@\s]+@")
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def redact_text(text: str) -> str:
    """Mask credential-shaped values before text reaches logs or users.

    Covers ``key=value``, JSON ``"key": "value"``, ``key is value``,
    whole Cookie/Set-Cookie headers, Bearer/Basic authorization and
    credentials embedded in URLs.
    """
    cleaned = _URL_CREDENTIALS_RE.sub(r"\1[redacted]@", str(text))
    cleaned = _COOKIE_HEADER_RE.sub(r"\1\2[redacted]", cleaned)
    cleaned = _AUTH_SCHEME_RE.sub(r"\1 [redacted]", cleaned)
    return _SENSITIVE_RE.sub(r"\1\2[redacted]", cleaned)


def sanitize_log_text(text: str) -> str:
    """One physical log line: redact, then neutralize control chars.

    Newlines/carriage returns in untrusted values (usernames, bios,
    server error text) are escaped so they cannot forge extra log
    entries; other control characters are dropped.
    """
    cleaned = redact_text(str(text))
    cleaned = cleaned.replace("\\", "\\\\")
    cleaned = cleaned.replace("\r", "\\r").replace("\n", "\\n")
    cleaned = cleaned.replace("\t", " ")
    return _CONTROL_RE.sub("", cleaned)


class SensitiveDataFilter(logging.Filter):
    """Logging filter that redacts credential-shaped values in records."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:  # noqa: BLE001 - never break logging itself
            message = str(record.msg)
        record.msg = sanitize_log_text(message)
        record.args = ()
        if record.exc_info and record.exc_info[0] is not None:
            # Formatter would append the raw traceback (with the
            # unredacted exception text); replace it with a
            # sanitized copy so debug logs stay secret-free.
            import traceback

            raw = "".join(traceback.format_exception(*record.exc_info))
            record.exc_text = sanitize_log_text(raw.rstrip("\n")).replace(
                "\\n", "\n"
            )
            record.exc_info = None
        return True


def setup_logging(level: str = "WARNING") -> None:
    """Configure structured logging to stderr at the given level."""
    numeric = getattr(logging, str(level).upper(), logging.WARNING)
    handler = logging.StreamHandler(sys.stderr)
    handler.addFilter(SensitiveDataFilter())
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    )
    root = logging.getLogger("insta_eye")
    for old in root.handlers:
        try:
            old.close()
        except Exception:  # noqa: BLE001 - handler cleanup is best effort
            logger.debug("old log handler close failed", exc_info=True)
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
    text = redact_text(str(exc))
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
    if re.search(r"\b429\b", text) or "too many requests" in lowered or "rate limit" in lowered:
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
    if isinstance(exc, PermissionError):
        return (
            "permission_denied",
            "Permission denied - choose a writable output folder.",
        )
    if getattr(exc, "errno", None) == errno.ENOSPC:
        return ("disk_full", "Not enough storage space for this download.")
    if isinstance(exc, FileNotFoundError):
        return (
            "destination_unavailable",
            "The destination folder is unavailable.",
        )
    return ("error", f"Error: {text or name}")


@dataclass(frozen=True)
class ErrorInfo:
    """Structured, user-safe description of one failure.

    ``code`` is stable across releases (safe to quote in bug
    reports); ``message`` and ``suggestion`` never contain session
    data or credentials; ``module`` records where it happened.
    """

    code: str
    category: str
    message: str
    suggestion: str
    severity: str  # "info", "warning" or "error"
    module: str = ""

    def to_dict(self) -> Dict[str, str]:
        return {
            "code": self.code,
            "category": self.category,
            "message": self.message,
            "suggestion": self.suggestion,
            "severity": self.severity,
            "module": self.module,
        }


# category -> (stable code, severity, safe troubleshooting suggestion)
_CATEGORY_INFO: Dict[str, Tuple[str, str, str]] = {
    "invalid_username": (
        "IE-1001", "warning",
        "Use 1-30 letters, digits, dots or underscores, or paste the "
        "profile URL.",
    ),
    "invalid_profile_url": (
        "IE-1002", "warning",
        "Paste a URL like instagram.com/<username>; post, reel and "
        "story links are not profile pages.",
    ),
    "invalid_argument": (
        "IE-1003", "warning", "Check the value you entered and retry.",
    ),
    "not_found": (
        "IE-2001", "warning",
        "Check the username spelling; the account may not exist.",
    ),
    "login_required": (
        "IE-2002", "warning",
        "Log in with option [7] using your own account, then retry.",
    ),
    "private": (
        "IE-2003", "warning",
        "Only an account that follows this private profile can view "
        "it; log in with such an account.",
    ),
    "forbidden": (
        "IE-2004", "warning",
        "Instagram refused this request; log in with option [7] or "
        "wait and retry.",
    ),
    "restricted": (
        "IE-2005", "warning",
        "This information is restricted; other public fields are "
        "still shown.",
    ),
    "unavailable": (
        "IE-2006", "info",
        "This field is unavailable right now; other fields are "
        "unaffected.",
    ),
    "no_pictures": (
        "IE-2007", "info", "This profile has no picture to download.",
    ),
    "rate_limited": (
        "IE-3001", "warning",
        "Wait before trying again; repeated requests extend the "
        "limit.",
    ),
    "timeout": (
        "IE-3002", "warning",
        "Check your connection and try again in a moment.",
    ),
    "connection": (
        "IE-3003", "warning",
        "Check your internet connection and try again.",
    ),
    "dependency_unavailable": (
        "IE-4001", "error",
        "Run python3 main.py --diagnostics and follow the exact "
        "install command it prints.",
    ),
    "unsupported_response": (
        "IE-4002", "error",
        "Instagram returned data this version cannot read; update "
        "the tool and its dependencies.",
    ),
    "bad_credentials": (
        "IE-5001", "warning",
        "Check the username and password; never share them or any "
        "OTP with anyone.",
    ),
    "two_factor": (
        "IE-5002", "info",
        "Enter the 2FA code from your authenticator app or SMS.",
    ),
    "session_expired": (
        "IE-5003", "warning", "Log in again with option [7].",
    ),
    "login_failed": (
        "IE-5004", "warning",
        "Check the account details and connection, then retry.",
    ),
    "checkpoint": (
        "IE-5005", "warning",
        "Approve the checkpoint in the Instagram app on the same "
        "connection, then retry.",
    ),
    "unsupported_media": (
        "IE-6001", "warning",
        "This media type is not supported; only public profile "
        "pictures, posts/reels and stories can be downloaded.",
    ),
    "invalid_signature": (
        "IE-6002", "error",
        "The downloaded bytes are not the expected media type, so "
        "nothing was saved. Retry on a stable connection.",
    ),
    "incomplete_download": (
        "IE-6003", "warning",
        "The download ended early and was discarded; retry on a "
        "stable connection.",
    ),
    "disk_full": (
        "IE-6004", "error",
        "Free some storage space, then retry the download.",
    ),
    "permission_denied": (
        "IE-6005", "error",
        "Choose a writable output folder and check its permissions.",
    ),
    "destination_unavailable": (
        "IE-6006", "error",
        "The destination folder is unavailable; check the output "
        "directory setting and storage.",
    ),
    "filename_collision": (
        "IE-6007", "info",
        "A file with that name already exists; the new download "
        "was saved with a numbered name instead of overwriting it.",
    ),
    "access_denied": (
        "IE-6008", "warning",
        "Access was denied; only public or authorized content can "
        "be downloaded.",
    ),
    "error": (
        "IE-9000", "error",
        "Retry; if it keeps happening, report the error code and "
        "module name.",
    ),
}


def error_info(
    category: str, message: str = "", module: str = ""
) -> ErrorInfo:
    """Build an :class:`ErrorInfo` for a known category."""
    code, severity, suggestion = _CATEGORY_INFO.get(
        category, _CATEGORY_INFO["error"]
    )
    known = category if category in _CATEGORY_INFO else "error"
    return ErrorInfo(
        code=code,
        category=known,
        message=redact_text(message) if message else suggestion,
        suggestion=suggestion,
        severity=severity,
        module=str(module or ""),
    )


def classify_error(exc: BaseException, module: str = "") -> ErrorInfo:
    """Classify an exception into a structured :class:`ErrorInfo`.

    Additive companion to :func:`map_error`, whose ``(category,
    message)`` contract is unchanged for existing callers.
    """
    name = type(exc).__name__
    if isinstance(exc, (ImportError, ModuleNotFoundError)) or name in (
        "ModuleNotFoundError",
        "ImportError",
    ):
        return error_info(
            "dependency_unavailable",
            "A required dependency is unavailable in this Python.",
            module,
        )
    text = redact_text(str(exc)).lower()
    if isinstance(exc, ValueError) and "profile url" in text:
        return error_info("invalid_profile_url", str(exc), module)
    if isinstance(exc, ValueError) and "invalid username" in text:
        return error_info("invalid_username", str(exc), module)
    if name in ("JSONDecodeError", "KeyError", "TypeError") and (
        "instagram" in text or "response" in text or "json" in text
    ):
        return error_info(
            "unsupported_response",
            "Instagram returned an unsupported response.",
            module,
        )
    if isinstance(exc, PermissionError) or getattr(exc, "errno", None) in (
        errno.EACCES, errno.EPERM,
    ):
        return error_info(
            "permission_denied",
            "Permission denied while writing the download.", module,
        )
    if getattr(exc, "errno", None) == errno.ENOSPC:
        return error_info(
            "disk_full", "Not enough storage space for this download.",
            module,
        )
    if isinstance(
        exc, (FileNotFoundError, NotADirectoryError, IsADirectoryError,
            FileExistsError)
    ):
        return error_info(
            "destination_unavailable",
            "The destination folder is unavailable.", module,
        )
    if isinstance(exc, ValueError) and "escapes the output" in text:
        return error_info(
            "destination_unavailable",
            "The output folder points outside the report directory; "
            "check the output directory setting.", module,
        )
    if isinstance(exc, ValueError):
        if "incomplete" in text or "ended early" in text:
            return error_info("incomplete_download", str(exc), module)
        if "not a valid image" in text or "signature" in text or (
            "unexpected content type" in text
        ):
            return error_info("invalid_signature", str(exc), module)
        if "unsupported" in text and "media" in text:
            return error_info("unsupported_media", str(exc), module)
    category, message = map_error(exc)
    return error_info(category, message, module)
