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
from pathlib import Path
from typing import Any, Callable, Optional, Tuple

from .errors import map_error
from .validation import confined_path, validate_username

logger = logging.getLogger("insta_eye.session")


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


def instaloader_available() -> bool:
    try:
        import instaloader  # noqa: F401
    except ImportError:
        return False
    return True


def session_file_path(session_dir: Path, username: str) -> Path:
    """Confined path of the session file for a validated username."""
    valid, name, reasons = validate_username(username)
    if not valid:
        raise ValueError("invalid username: " + "; ".join(reasons))
    return confined_path(Path(session_dir), f"session-{name.lower()}")


def secure_session_file(path: Path) -> bool:
    """Set owner-only permissions; returns False where unsupported."""
    try:
        os.chmod(path, 0o600)
        return True
    except (OSError, NotImplementedError):
        logger.debug("could not set 0o600 permissions on %s", path)
        return False


def save_session(loader: Any, session_dir: Path, username: str) -> Path:
    """Save the loader session to its file and lock down permissions."""
    path = session_file_path(session_dir, username)
    path.parent.mkdir(parents=True, exist_ok=True)
    loader.save_session_to_file(str(path))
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
        return self.username or getattr(self._loader.context, "username", None)

    def try_saved_session(self, username: str) -> Tuple[bool, str]:
        """Load a saved session; report expired/invalid ones clearly."""
        path = session_file_path(self.session_dir, username)
        if not path.is_file():
            return False, "no saved session found"
        try:
            self.loader.load_session_from_file(username.lower(), str(path))
        except Exception as exc:  # noqa: BLE001 - reported, not swallowed
            category, message = map_error(exc)
            logger.warning("saved session load failed (%s)", category)
            return False, (
                "saved session is expired or invalid - "
                f"please log in again. ({message})"
            )
        if self.is_logged_in:
            self.username = username.lower()
            secure_session_file(path)
            return True, f"logged in as @{self.username} (saved session)"
        return False, (
            "saved session is expired or invalid - please log in again."
        )

    def login(self, username: str, password: str) -> Tuple[bool, str]:
        """Log in with a password that is cleared after the attempt."""
        valid, name, reasons = validate_username(username)
        if not valid:
            return False, "invalid username: " + "; ".join(reasons)
        try:
            self.loader.login(name, password)
        except Exception as exc:  # noqa: BLE001 - mapped for the user
            if type(exc).__name__ == "TwoFactorAuthRequiredException":
                return False, "two_factor_required"
            category, message = map_error(exc)
            logger.warning("login failed (%s)", category)
            return False, message
        finally:
            password = ""  # clear the local reference
            del password
        self.username = name.lower()
        save_session(self.loader, self.session_dir, name)
        return True, f"logged in as @{self.username}. Session saved securely."

    def two_factor_login(self, username: str, code: str) -> Tuple[bool, str]:
        """Complete a 2FA login with the code from the user's own app."""
        code = code.strip().replace(" ", "")
        if not code.isdigit() or not (6 <= len(code) <= 8):
            return False, "2FA code must be 6-8 digits."
        try:
            self.loader.two_factor_login(code)
        except Exception as exc:  # noqa: BLE001
            category, message = map_error(exc)
            logger.warning("2FA login failed (%s)", category)
            return False, message
        self.username = username.lower()
        save_session(self.loader, self.session_dir, username)
        return True, "logged in with 2FA. Session saved securely."

    def interactive_login(
        self,
        input_fn: Callable[[str], str] = input,
        password_fn: Callable[[str], str] = getpass.getpass,
    ) -> Tuple[bool, str]:
        """Prompt-driven login: saved session first, then password."""
        raw = input_fn("[?] Instagram username: ")
        valid, name, reasons = validate_username(raw)
        if not valid:
            return False, "invalid username: " + "; ".join(reasons)
        ok, message = self.try_saved_session(name)
        if ok:
            return True, message
        password = password_fn("[?] Instagram password (hidden): ")
        if not password:
            return False, "no password entered."
        ok, message = self.login(name, password)
        password = ""
        del password
        if not ok and message == "two_factor_required":
            code = input_fn("[?] Enter the 2FA code from your app/SMS: ")
            return self.two_factor_login(name, code)
        return ok, message

    def logout(self) -> Tuple[bool, str]:
        """Log out and delete the saved session file."""
        username = self.logged_in_as
        try:
            if self._loader is not None:
                self._loader.context.log_out()
        except Exception:  # noqa: BLE001 - file deletion still proceeds
            logger.debug("context logout failed", exc_info=True)
        removed = delete_session(self.session_dir, username) if username else False
        self.username = None
        if removed:
            return True, "logged out and session file deleted."
        return True, "logged out."
