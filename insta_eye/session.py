# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Safe Instagram session management.

Passwords are typed hidden, used once for login, cleared from the
local variable, and never stored or printed. Only the Instaloader
session file is kept, with owner-only (0o600) permissions where the
filesystem supports POSIX permissions. Logout deletes the file.
"""

from __future__ import annotations

import getpass
import logging
import os
import stat
import time
import unicodedata
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from .errors import error_info, map_error
from .validation import parse_profile_reference

logger = logging.getLogger("insta_eye.session")

# A saved session older than this earns a gentle hint only; age alone
# never proves a session has expired.
STALE_SESSION_DAYS = 30

CHECKPOINT_GUIDANCE = (
    "Complete the checkpoint in the official Instagram app:\n"
    "  1. Open the Instagram app on the same connection.\n"
    "  2. Finish the verification there (for example, approve "
    "'This was me').\n"
    "  3. Come back here and retry with option [7].\n"
    "INSTA EYE cannot complete a checkpoint for you. Never share "
    "your password or OTP with anyone."
)


def humanize_age(seconds: float) -> str:
    """Short human age for a session file, from its mtime only."""
    seconds = max(0.0, float(seconds))
    if seconds < 90:
        return "just now"
    minutes = seconds / 60
    if minutes < 90:
        return f"{int(round(minutes))} minutes ago"
    hours = minutes / 60
    if hours < 36:
        return f"{int(round(hours))} hours ago"
    days = hours / 24
    if days < 60:
        return f"{int(round(days))} days ago"
    return f"{int(round(days / 30.44))} months ago"


def _coded(category: str, message: str) -> str:
    """Prefix a message with its stable IE code."""
    return f"[{error_info(category).code}] {message}"


def _guided(category: str, message: str) -> str:
    """Coded message, with official-app steps for checkpoints."""
    text = _coded(category, message)
    if category == "checkpoint":
        text = f"{text}\n{CHECKPOINT_GUIDANCE}"
    return text


# Categories whose mapped message is fixed text written by this
# tool. Any other category can carry raw server/exception text,
# which must never reach the user during login: a server response
# could echo credential-shaped values that pattern redaction
# cannot recognize (for example a bare value with no key name).
_SAFE_LOGIN_CATEGORIES = frozenset({
    "bad_credentials", "two_factor", "session_expired",
    "checkpoint", "rate_limited", "timeout", "connection",
    "login_required", "forbidden", "private", "not_found",
    "invalid_argument", "invalid_username",
})

# Saved-session load failures where asking for the password next
# would only add another login attempt against a rate limit, a
# checkpoint or a broken connection. The flow stops instead.
_HARD_STOP_CODES = (
    "[IE-3001]", "[IE-3002]", "[IE-3003]", "[IE-5004]", "[IE-5005]",
)

MAX_SESSION_BYTES = 5 * 1024 * 1024


def _safe_login_failure(category: str, message: str) -> str:
    """Coded login failure that never echoes raw exception text."""
    if category in _SAFE_LOGIN_CATEGORIES:
        return _guided(category, message)
    return _coded(
        "login_failed",
        "login could not be completed. Check the account details "
        "and connection, wait a while, then try again. Never share "
        "your password or OTP with anyone.",
    )


def normalize_two_factor_code(raw: object) -> Optional[str]:
    """ASCII 2FA code from any keyboard's decimal digits, or None.

    Spaces and hyphens used for grouping are removed. Characters
    that merely look numeric (superscripts, fractions) are not
    decimal digits and are rejected instead of being sent on.
    """
    digits: List[str] = []
    for char in str(raw or ""):
        if char in " -":
            continue
        try:
            digits.append(str(unicodedata.decimal(char)))
        except (TypeError, ValueError):
            return None
    code = "".join(digits)
    return code if 6 <= len(code) <= 8 else None


def _permissions_locked_down(path: Path) -> bool:
    """True when no group/other access bits are set (POSIX)."""
    if os.name != "posix":
        return True
    try:
        return not (stat.S_IMODE(path.stat().st_mode) & 0o077)
    except OSError:
        return True


def make_loader() -> Any:
    """Create a fresh Instaloader instance with sane defaults."""
    import instaloader

    return instaloader.Instaloader(
        download_pictures=True,
        download_videos=True,
        download_video_thumbnails=False,
        download_geotags=False,
        download_comments=False,
        save_metadata=False,
        compress_json=False,
        quiet=True,
    )


def session_file_path(session_dir: Path, username: str) -> Path:
    """Confined path of the session file for a validated username.

    The final component is deliberately not resolved: a symlink
    planted at the session path must be seen (and refused or
    removed) as a link, never silently followed to its target.
    The validated username cannot contain a path separator, so the
    joined path always stays directly inside ``session_dir``.
    """
    valid, name, reasons = parse_profile_reference(username)
    if not valid:
        raise ValueError("invalid username: " + "; ".join(reasons))
    return Path(session_dir).expanduser() / f"session-{name.lower()}"


def secure_session_file(path: Path) -> bool:
    """Set owner-only permissions; returns False where unsupported."""
    try:
        os.chmod(path, 0o600)
        return True
    except (OSError, NotImplementedError):
        logger.debug("could not set 0o600 permissions on %s", path)
        return False


def save_session(loader: Any, session_dir: Path, username: str) -> Path:
    """Save the loader session atomically with owner-only access.

    The session is written to a fresh owner-only (0o600) temporary
    file in the same folder, validated, then moved over the final
    path with ``os.replace``. An interrupted or failed save can
    therefore never replace a working session with a partial one,
    the session is never briefly world-readable, and a symlink
    planted at the final path is replaced as a link, never
    followed to its target.
    """
    path = session_file_path(session_dir, username)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_dir() and not path.is_symlink():
        raise IsADirectoryError(f"session path is a folder: {path.name}")
    token = os.urandom(6).hex()
    tmp = path.parent / f".{path.name}.tmp-{os.getpid()}-{token}"
    flags = (
        os.O_CREAT | os.O_EXCL | os.O_WRONLY
        | getattr(os, "O_NOFOLLOW", 0)
    )
    fd = os.open(tmp, flags, 0o600)
    os.close(fd)
    try:
        secure_session_file(tmp)
        loader.save_session_to_file(str(tmp))
        if tmp.is_symlink() or not tmp.is_file():
            raise OSError("session save did not produce a regular file")
        size = tmp.stat().st_size
        if size == 0 or size > MAX_SESSION_BYTES:
            raise OSError("session save produced an invalid file")
        secure_session_file(tmp)
        os.replace(tmp, path)
    except BaseException:
        try:
            if tmp.is_symlink() or tmp.exists():
                tmp.unlink()
        except OSError:
            logger.debug("could not remove temporary session file")
        raise
    secure_session_file(path)
    return path


def delete_session(session_dir: Path, username: str) -> bool:
    """Delete the saved session file; True when a file was removed."""
    try:
        path = session_file_path(session_dir, username)
    except ValueError:
        return False
    try:
        path.unlink()
        return True
    except FileNotFoundError:
        return False
    except OSError:
        logger.warning("could not delete session file %s", path)
        return False


class SessionManager:
    """Owns the shared Instaloader instance and login state."""

    def __init__(
        self,
        session_dir: Path,
        loader_factory: Callable[[], Any] = make_loader,
    ) -> None:
        self.session_dir = Path(session_dir)
        self._loader_factory = loader_factory
        self._loader: Optional[Any] = None
        self.username: Optional[str] = None

    @property
    def loader(self) -> Any:
        if self._loader is None:
            self._loader = self._loader_factory()
        return self._loader

    @property
    def is_logged_in(self) -> bool:
        if self._loader is None:
            return False
        try:
            return bool(self._loader.context.is_logged_in)
        except Exception:  # noqa: BLE001 - status check must not crash UI
            logger.debug("login status check failed", exc_info=True)
            return False

    @property
    def logged_in_as(self) -> Optional[str]:
        if not self.is_logged_in:
            return None
        if self.username:
            return self.username
        loader = self._loader
        if loader is None:
            return None
        try:
            return loader.context.username
        except Exception:  # noqa: BLE001 - display value only
            logger.debug("context username unavailable", exc_info=True)
            return None

    def _saved_session_files(self) -> Dict[str, Path]:
        """Regular ``session-<username>`` files, newest last.

        Only names and metadata are read here, never file contents.
        Symlinks and non-regular entries are ignored, and the scan
        is bounded so a crowded folder stays cheap.
        """
        # Filter by name first: the default session folder is the
        # project folder, which can hold far more than 200 other
        # files, and they must not push a real session file out of
        # the scan. Only plausible session files are stat'ed, empty
        # or oversized files are not usable sessions, and the
        # candidate list is trimmed to the newest entries so a
        # crowded folder stays bounded.
        candidates: List[Tuple[float, str, Path]] = []
        try:
            with os.scandir(self.session_dir) as scan:
                for entry in scan:
                    if not entry.name.startswith("session-"):
                        continue
                    name = entry.name[len("session-"):]
                    valid, parsed, _ = parse_profile_reference(name)
                    if not valid or parsed.lower() != name:
                        continue
                    try:
                        if entry.is_symlink() or not entry.is_file():
                            continue
                        info = entry.stat()
                    except OSError:
                        continue
                    if info.st_size == 0 or info.st_size > MAX_SESSION_BYTES:
                        continue
                    candidates.append(
                        (info.st_mtime, name, Path(entry.path))
                    )
                    if len(candidates) > 400:
                        candidates.sort(key=lambda item: item[0])
                        candidates = candidates[-200:]
        except OSError:
            return {}
        candidates.sort(key=lambda item: item[0])
        return {name: path for _, name, path in candidates[-200:]}

    def session_status(
        self, now: Optional[float] = None
    ) -> Dict[str, Any]:
        """Real session state for display; contents are never read.

        States: ``logged_in``, ``saved_unverified`` (a session file
        exists but has not been loaded in this run) and ``none``.
        Age comes from the file mtime and is a hint only. A file
        timestamp in the future (device clock moved) is reported
        as such instead of a misleading "just now".
        """
        moment = time.time() if now is None else now
        files = self._saved_session_files()

        def describe(path: Optional[Path]) -> Dict[str, Any]:
            age: Optional[float] = None
            future = False
            if path is not None:
                try:
                    delta = moment - path.stat().st_mtime
                except OSError:
                    delta = None
                if delta is not None:
                    future = delta < -60
                    age = max(0.0, delta)
            return {
                "age_seconds": age,
                "age_text": (
                    humanize_age(age)
                    if age is not None and not future else None
                ),
                "stale": bool(
                    age is not None and not future
                    and age > STALE_SESSION_DAYS * 86400
                ),
                "future": future,
            }

        if self.is_logged_in:
            username = self.logged_in_as
            path = (
                files.get(username.lower())
                if isinstance(username, str) else None
            )
            return {
                "state": "logged_in",
                "username": username,
                **describe(path),
            }
        if files:
            # _saved_session_files returns newest last.
            username, path = next(reversed(list(files.items())))
            return {
                "state": "saved_unverified",
                "username": username,
                **describe(path),
            }
        return {
            "state": "none",
            "username": None,
            "age_seconds": None,
            "age_text": None,
            "stale": False,
            "future": False,
        }

    def status_line(self, now: Optional[float] = None) -> str:
        """One-line session status for the dashboard and module 7."""
        status = self.session_status(now)
        age_text = status["age_text"]
        if status["state"] == "logged_in":
            line = f"Logged in as @{status['username']}"
            if status["future"]:
                line += (
                    " (session saved time is in the future; "
                    "check the device clock)"
                )
            elif age_text:
                line += f" (session saved {age_text})"
            return line
        if status["state"] == "saved_unverified":
            line = (
                f"Saved session for @{status['username']} found"
            )
            if status["future"]:
                line += (
                    " (saved time is in the future; "
                    "check the device clock)"
                )
            elif age_text:
                line += f" (saved {age_text})"
            line += " - not verified yet; option 7 loads it"
            if status["stale"]:
                line += (
                    ". Older sessions can stop working; if loading "
                    "fails, log in again"
                )
            return line
        return "Not logged in (option 7)"

    def _context_username(self) -> Optional[str]:
        """Validated username reported by the loader, if any."""
        if self._loader is None:
            return None
        try:
            raw = self._loader.context.username
        except Exception:  # noqa: BLE001 - display value only
            return None
        if not isinstance(raw, str):
            return None
        valid, name, _ = parse_profile_reference(raw)
        return name.lower() if valid else None

    def _clear_partial_login(self, was_logged_in: bool) -> bool:
        """Clear a half-finished login; True when none remains.

        A failed load/login must not leave a live in-memory
        session behind a failure message. A login that existed
        before the attempt is left untouched.
        """
        if was_logged_in or not self.is_logged_in:
            return True
        try:
            if self._loader is not None:
                self._loader.context.log_out()
        except Exception:  # noqa: BLE001 - verified below
            logger.debug("partial login clear failed", exc_info=True)
        if not self.is_logged_in:
            self.username = None
            return True
        return False

    def _finish_login(self, name: str, prefix: str) -> Tuple[bool, str]:
        """Verify a login really took, then save the session."""
        try:
            completed = bool(self.loader.context.is_logged_in)
        except Exception:  # noqa: BLE001 - treated as not completed
            completed = False
        if not completed:
            self.username = None
            return False, _coded(
                "login_failed",
                "login did not complete. Wait a while, then try "
                "again with option [7].",
            )
        self.username = name.lower()
        try:
            path = save_session(self.loader, self.session_dir, name)
        except Exception as exc:  # noqa: BLE001 - login itself succeeded
            logger.warning("session save failed (%s)", type(exc).__name__)
            return True, (
                f"{prefix}, but the session could not be saved; "
                "you may need to log in again next time."
            )
        if not _permissions_locked_down(path):
            return True, (
                f"{prefix}. Session saved, but owner-only "
                "permissions could not be set on this storage; "
                "keep the session folder private and never share "
                "the session file."
            )
        return True, f"{prefix}. Session saved securely."

    def delete_saved_session(
        self, username: str
    ) -> Tuple[bool, str]:
        """Delete one saved session file with a coded outcome."""
        valid, name, _ = parse_profile_reference(username)
        if not valid:
            return False, _coded(
                "invalid_username",
                "invalid username; no session file was touched.",
            )
        name = name.lower()
        path = session_file_path(self.session_dir, name)
        existed = path.is_symlink() or path.exists()
        if not existed:
            return True, (
                f"No saved session file for @{name} was present."
            )
        if delete_session(self.session_dir, name):
            note = ""
            if self.is_logged_in and (
                self.username == name
                or self._context_username() == name
            ):
                note = (
                    " This run is still logged in; use logout to "
                    "end the in-memory login too."
                )
            elif self.username == name:
                self.username = None
            return True, f"Saved session for @{name} deleted.{note}"
        return False, _coded(
            "permission_denied",
            "the saved session file could not be deleted. Check the "
            "session folder permissions, or delete the file "
            f"'{path.name}' manually.",
        )

    def try_saved_session(self, username: str) -> Tuple[bool, str]:
        """Load a saved session; report expired/invalid ones clearly."""
        valid, name, reasons = parse_profile_reference(username)
        if not valid:
            return False, _coded(
                "invalid_username",
                "invalid username: " + "; ".join(reasons),
            )
        name = name.lower()
        path = session_file_path(self.session_dir, name)
        if path.is_symlink():
            return False, _coded(
                "session_expired",
                "the saved session is a link and is not trusted - "
                "please log in again.",
            )
        if not path.is_file():
            return False, "no saved session found"
        try:
            size = path.stat().st_size
        except OSError:
            return False, "no saved session found"
        if size == 0 or size > MAX_SESSION_BYTES:
            return False, _coded(
                "session_expired",
                "saved session file is invalid - "
                "please log in again.",
            )
        secure_session_file(path)
        was_logged_in = self.is_logged_in
        try:
            self.loader.load_session_from_file(name, str(path))
        except Exception as exc:  # noqa: BLE001 - reported, not swallowed
            if not self._clear_partial_login(was_logged_in):
                return False, _coded(
                    "login_failed",
                    "the saved session could not be loaded and this "
                    "run could not clear the partial login; exit "
                    "INSTA EYE now.",
                )
            category, message = map_error(exc)
            logger.warning("saved session load failed (%s)", category)
            if category in (
                "checkpoint", "rate_limited", "timeout", "connection",
            ):
                # Not an expired session: a password attempt now
                # would only add load against the same limit or
                # broken connection, so the caller stops here.
                return False, _safe_login_failure(category, message)
            return False, _coded(
                "session_expired",
                "saved session is expired or invalid - "
                "please log in again.",
            )
        if not self.is_logged_in:
            return False, _coded(
                "session_expired",
                "saved session is expired or invalid - please log in again.",
            )
        actual = self._context_username()
        if actual is not None and actual != name:
            # The file belongs to a different account than its
            # name claims; clear it from memory and never report
            # the requested name as logged in.
            if not self._clear_partial_login(was_logged_in):
                return False, _coded(
                    "login_failed",
                    "the saved session belongs to a different "
                    "account and this run could not clear it; exit "
                    "INSTA EYE now.",
                )
            return False, _coded(
                "session_expired",
                "the saved session belongs to a different account "
                "than its file name - please log in again.",
            )
        self.username = name
        secure_session_file(path)
        message = f"logged in as @{name} (saved session)"
        if not _permissions_locked_down(path):
            message += (
                ". Owner-only permissions could not be set on "
                "this storage; keep the session folder private."
            )
        return True, message

    def login(self, username: str, password: str) -> Tuple[bool, str]:
        """Log in with a password that is cleared after the attempt."""
        valid, name, reasons = parse_profile_reference(username)
        if not valid:
            return False, _coded(
                "invalid_username",
                "invalid username: " + "; ".join(reasons),
            )
        was_logged_in = self.is_logged_in
        try:
            self.loader.login(name, password)
        except Exception as exc:  # noqa: BLE001 - mapped for the user
            if type(exc).__name__ == "TwoFactorAuthRequiredException":
                return False, "two_factor_required"
            self._clear_partial_login(was_logged_in)
            category, message = map_error(exc)
            logger.warning("login failed (%s)", category)
            return False, _safe_login_failure(category, message)
        finally:
            password = ""  # clear the local reference
            del password
        return self._finish_login(name, f"logged in as @{name.lower()}")

    def two_factor_login(self, username: str, code: str) -> Tuple[bool, str]:
        """Complete a 2FA login with the code from the user's own app."""
        valid, name, reasons = parse_profile_reference(username)
        if not valid:
            return False, _coded(
                "invalid_username",
                "invalid username: " + "; ".join(reasons),
            )
        normalized = normalize_two_factor_code(code)
        if normalized is None:
            return False, _coded(
                "two_factor", "2FA code must be 6-8 digits."
            )
        was_logged_in = self.is_logged_in
        try:
            self.loader.two_factor_login(normalized)
        except Exception as exc:  # noqa: BLE001
            self._clear_partial_login(was_logged_in)
            category, message = map_error(exc)
            logger.warning("2FA login failed (%s)", category)
            return False, _safe_login_failure(category, message)
        return self._finish_login(name, "logged in with 2FA")

    def interactive_login(
        self,
        input_fn: Callable[[str], str] = input,
        password_fn: Callable[[str], str] = getpass.getpass,
        username: Optional[str] = None,
        notify_fn: Optional[Callable[[str], None]] = None,
    ) -> Tuple[bool, str]:
        """Prompt-driven login: saved session first, then password.

        An expired or invalid saved session is reported through
        ``notify_fn`` (when given) and the flow continues straight
        to a fresh password login for the same account. A rate
        limit, checkpoint or connection failure while loading the
        saved session stops the flow instead of adding a password
        attempt on top of it.
        """
        raw = username if username else input_fn(
            "[?] Instagram username: "
        )
        valid, name, reasons = parse_profile_reference(raw)
        if not valid:
            return False, _coded(
                "invalid_username",
                "invalid username: " + "; ".join(reasons),
            )
        ok, message = self.try_saved_session(name)
        if ok:
            return True, message
        if message.startswith(_HARD_STOP_CODES):
            return False, message
        if notify_fn is not None and "no saved session" not in message:
            notify_fn(message)
            notify_fn("Log in again with your password below.")
        password = password_fn("[?] Instagram password (hidden): ")
        if not password:
            return False, _coded(
                "bad_credentials", "no password entered."
            )
        ok, message = self.login(name, password)
        password = ""
        del password
        if not ok and message == "two_factor_required":
            code = input_fn("[?] Enter the 2FA code from your app/SMS: ")
            return self.two_factor_login(name, code)
        return ok, message

    def logout(self) -> Tuple[bool, str]:
        """Log out and delete the saved session file.

        The outcome is verified: if the in-memory login could not
        be cleared, that is reported honestly instead of claiming
        a clean logout, and an unusable username from the loader
        context can never crash the flow or aim deletion at a
        path outside the session folder.
        """
        was_logged_in = self.is_logged_in
        candidates = [self.username, self._context_username()]
        username = next(
            (item for item in candidates if item), None
        )
        try:
            if self._loader is not None:
                self._loader.context.log_out()
        except Exception:  # noqa: BLE001 - file deletion still proceeds
            logger.debug("context logout failed", exc_info=True)
        self.username = None
        still_logged_in = self.is_logged_in
        removed = False
        existed = False
        path: Optional[Path] = None
        if username:
            path = session_file_path(self.session_dir, username)
            existed = path.is_symlink() or path.exists()
            removed = delete_session(self.session_dir, username)
        if still_logged_in:
            detail = (
                "the session file was deleted, but this run could "
                "not clear the in-memory login; exit INSTA EYE now"
                if removed else
                "this run could not clear the in-memory login; "
                "exit INSTA EYE now"
            )
            return False, _coded("login_failed", detail + ".")
        if removed:
            return True, "logged out and session file deleted."
        if existed and path is not None:
            return False, _coded(
                "permission_denied",
                "logged out, but the session file could not be "
                "deleted. Check the session folder permissions, or "
                f"delete the file '{path.name}' manually.",
            )
        if was_logged_in:
            return True, (
                "logged out. No saved session file was present."
            )
        return True, (
            "Not logged in - no saved session to delete."
        )
