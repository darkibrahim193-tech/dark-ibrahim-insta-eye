# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Function 07 (Login to Instagram) handler/session tests.

Mocked loader only: no live Instagram, no real credentials. Covers
session status detail (state + file age, never contents), guided
checkpoint steps, expired-session re-login, 2FA success/failure,
logout and saved-session deletion outcomes, and credential/code
redaction in messages and logs.
"""

import io
import logging
import os
import re
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from insta_eye import ui  # noqa: E402
from insta_eye.app import InstaEyeApp  # noqa: E402
from insta_eye.config import Config  # noqa: E402
from insta_eye.session import (  # noqa: E402
    SessionManager,
    humanize_age,
    session_file_path,
)

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
SECRET_MARKER = "synthetic-session-content-marker"


class BadCredentialsException(Exception):
    pass


class ConnectionException(Exception):
    pass


class TwoFactorAuthRequiredException(Exception):
    pass


class FakeContext:
    def __init__(self):
        self.is_logged_in = False
        self.username = None

    def log_out(self):
        self.is_logged_in = False
        self.username = None


class FakeLoader:
    """Synthetic Instaloader stand-in; no network, no real account."""

    def __init__(self):
        self.context = FakeContext()
        self.login_error = None
        self.two_factor_error = None
        self.load_error = None
        self.require_two_factor = False

    def login(self, username, password):
        if self.login_error is not None:
            raise self.login_error
        if password != "correct-horse":
            raise BadCredentialsException("bad password")
        if self.require_two_factor:
            raise TwoFactorAuthRequiredException("2FA needed")
        self.context.is_logged_in = True
        self.context.username = username

    def two_factor_login(self, code):
        if self.two_factor_error is not None:
            raise self.two_factor_error
        if code != "123456":
            raise BadCredentialsException("bad code")
        self.context.is_logged_in = True

    def save_session_to_file(self, filename=None):
        Path(filename).write_text(SECRET_MARKER, encoding="utf-8")

    def load_session_from_file(self, username, filename=None):
        if self.load_error is not None:
            raise self.load_error
        content = Path(filename).read_text(encoding="utf-8")
        if content != SECRET_MARKER:
            raise ConnectionException("401 login required")
        self.context.is_logged_in = True
        self.context.username = username


def make_manager(tmp):
    loader = FakeLoader()
    manager = SessionManager(Path(tmp), loader_factory=lambda: loader)
    return manager, loader


def write_session(tmp, username="dark.ibrahim", age_days=0):
    path = session_file_path(Path(tmp), username)
    path.write_text(SECRET_MARKER, encoding="utf-8")
    if age_days:
        moment = time.time() - age_days * 86400
        os.utime(path, (moment, moment))
    return path


class _ListHandler(logging.Handler):
    def __init__(self):
        super().__init__(level=logging.DEBUG)
        self.messages = []

    def emit(self, record):
        self.messages.append(record.getMessage())


def capture_session_logs():
    """Context manager collecting insta_eye.session log messages."""
    import contextlib

    @contextlib.contextmanager
    def _capture():
        logger = logging.getLogger("insta_eye.session")
        handler = _ListHandler()
        old_level = logger.level
        logger.addHandler(handler)
        logger.setLevel(logging.DEBUG)
        try:
            yield handler.messages
        finally:
            logger.removeHandler(handler)
            logger.setLevel(old_level)

    return _capture()


class SessionStatusTests(unittest.TestCase):
    def test_no_session_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager, _ = make_manager(tmp)
            status = manager.session_status()
            self.assertEqual(status["state"], "none")
            self.assertIsNone(status["username"])
            self.assertEqual(
                manager.status_line(), "Not logged in (option 7)"
            )

    def test_saved_unverified_status_age_and_stale_hint(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager, _ = make_manager(tmp)
            path = write_session(tmp, age_days=40)
            now = path.stat().st_mtime + 40 * 86400
            status = manager.session_status(now=now)
            self.assertEqual(status["state"], "saved_unverified")
            self.assertEqual(status["username"], "dark.ibrahim")
            self.assertEqual(status["age_text"], "40 days ago")
            self.assertTrue(status["stale"])
            line = manager.status_line(now=now)
            self.assertIn("Saved session for @dark.ibrahim", line)
            self.assertIn("not verified yet", line)
            self.assertIn("Older sessions can stop working", line)
            self.assertNotIn(SECRET_MARKER, line)

    def test_logged_in_status_shows_session_age(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager, _ = make_manager(tmp)
            ok, _ = manager.login("dark.ibrahim", "correct-horse")
            self.assertTrue(ok)
            path = session_file_path(Path(tmp), "dark.ibrahim")
            now = path.stat().st_mtime + 2 * 3600
            status = manager.session_status(now=now)
            self.assertEqual(status["state"], "logged_in")
            self.assertEqual(status["age_text"], "2 hours ago")
            self.assertFalse(status["stale"])
            self.assertIn(
                "Logged in as @dark.ibrahim (session saved 2 hours ago)",
                manager.status_line(now=now),
            )

    def test_humanize_age_boundaries(self):
        self.assertEqual(humanize_age(-5), "just now")
        self.assertEqual(humanize_age(30), "just now")
        self.assertEqual(humanize_age(5 * 60), "5 minutes ago")
        self.assertEqual(humanize_age(3 * 3600), "3 hours ago")
        self.assertEqual(humanize_age(2 * 86400), "2 days ago")
        self.assertEqual(humanize_age(90 * 86400), "3 months ago")

    def test_symlink_session_not_reported_as_saved(self):
        if os.name != "posix":
            self.skipTest("POSIX symlinks only")
        with tempfile.TemporaryDirectory() as tmp:
            manager, _ = make_manager(tmp)
            target = Path(tmp) / "elsewhere"
            target.write_text(SECRET_MARKER, encoding="utf-8")
            path = session_file_path(Path(tmp), "dark.ibrahim")
            path.symlink_to(target)
            self.assertEqual(manager.session_status()["state"], "none")
            ok, message = manager.try_saved_session("dark.ibrahim")
            self.assertFalse(ok)
            self.assertIn("[IE-5003]", message)
            self.assertIn("not trusted", message)


class LoginFlowTests(unittest.TestCase):
    def test_saved_session_loads_without_password_prompt(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager, _ = make_manager(tmp)
            write_session(tmp)
            password_fn = MagicMock(
                side_effect=AssertionError("password must not be asked")
            )
            ok, message = manager.interactive_login(
                input_fn=lambda prompt="": "dark.ibrahim",
                password_fn=password_fn,
            )
            self.assertTrue(ok)
            self.assertIn("saved session", message)
            self.assertTrue(manager.is_logged_in)

    def test_expired_saved_session_offers_relogin(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager, _ = make_manager(tmp)
            path = session_file_path(Path(tmp), "dark.ibrahim")
            path.write_text("expired-junk", encoding="utf-8")
            notices = []
            ok, message = manager.interactive_login(
                input_fn=lambda prompt="": "dark.ibrahim",
                password_fn=lambda prompt="": "correct-horse",
                notify_fn=notices.append,
            )
            self.assertTrue(ok)
            self.assertIn("Session saved securely", message)
            self.assertTrue(any("[IE-5003]" in n for n in notices))
            self.assertTrue(
                any("Log in again" in n for n in notices)
            )

    def test_oversized_session_file_coded(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager, _ = make_manager(tmp)
            path = session_file_path(Path(tmp), "dark.ibrahim")
            path.write_bytes(b"x" * (5 * 1024 * 1024 + 1))
            ok, message = manager.try_saved_session("dark.ibrahim")
            self.assertFalse(ok)
            self.assertIn("[IE-5003]", message)
            self.assertFalse(manager.is_logged_in)

    def test_checkpoint_login_guided_steps(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager, loader = make_manager(tmp)
            loader.login_error = ConnectionException(
                "checkpoint_required for this account"
            )
            ok, message = manager.login(
                "dark.ibrahim", "correct-horse"
            )
            self.assertFalse(ok)
            self.assertIn("[IE-5005]", message)
            self.assertIn("official Instagram app", message)
            self.assertIn("This was me", message)
            self.assertIn("retry with option [7]", message)
            self.assertIn("Never share your password or OTP", message)
            self.assertNotIn("correct-horse", message)

    def test_two_factor_success_code_never_logged(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager, loader = make_manager(tmp)
            loader.require_two_factor = True
            answers = iter(["dark.ibrahim", "123456"])
            with capture_session_logs() as log_messages:
                ok, message = manager.interactive_login(
                    input_fn=lambda prompt="": next(answers),
                    password_fn=lambda prompt="": "correct-horse",
                )
            self.assertTrue(ok)
            self.assertIn("2FA", message)
            self.assertNotIn("123456", message)
            self.assertNotIn("correct-horse", message)
            joined = "\n".join(log_messages)
            self.assertNotIn("123456", joined)
            self.assertNotIn("correct-horse", joined)

    def test_two_factor_failure_and_invalid_format(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager, _ = make_manager(tmp)
            ok, message = manager.two_factor_login(
                "dark.ibrahim", "12ab"
            )
            self.assertFalse(ok)
            self.assertIn("[IE-5002]", message)
            ok, message = manager.two_factor_login(
                "dark.ibrahim", "654321"
            )
            self.assertFalse(ok)
            self.assertIn("[IE-5001]", message)
            self.assertNotIn("654321", message)

    def test_wrong_password_coded_and_never_echoed(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager, _ = make_manager(tmp)
            with capture_session_logs() as log_messages:
                ok, message = manager.login(
                    "dark.ibrahim", "wrong-secret-value"
                )
            self.assertFalse(ok)
            self.assertIn("[IE-5001]", message)
            self.assertIn("Wrong username or password", message)
            self.assertNotIn("wrong-secret-value", message)
            self.assertNotIn(
                "wrong-secret-value", "\n".join(log_messages)
            )

    def test_blank_and_invalid_username_and_blank_password(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager, _ = make_manager(tmp)
            for raw in ("", "../evil", "bad name!"):
                ok, message = manager.interactive_login(
                    input_fn=lambda prompt="", raw=raw: raw,
                    password_fn=lambda prompt="": "correct-horse",
                )
                self.assertFalse(ok)
                self.assertIn("[IE-1001]", message)
            ok, message = manager.interactive_login(
                input_fn=lambda prompt="": "dark.ibrahim",
                password_fn=lambda prompt="": "",
            )
            self.assertFalse(ok)
            self.assertIn("[IE-5001]", message)
            self.assertIn("no password entered", message)


class LogoutTests(unittest.TestCase):
    def test_logout_deletes_session_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager, _ = make_manager(tmp)
            manager.login("dark.ibrahim", "correct-horse")
            path = session_file_path(Path(tmp), "dark.ibrahim")
            self.assertTrue(path.is_file())
            ok, message = manager.logout()
            self.assertTrue(ok)
            self.assertIn("session file deleted", message)
            self.assertFalse(path.exists())
            self.assertEqual(manager.session_status()["state"], "none")

    def test_logout_without_session_clear_message(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager, _ = make_manager(tmp)
            ok, message = manager.logout()
            self.assertTrue(ok)
            self.assertIn("Not logged in", message)
            self.assertIn("no saved session to delete", message)

    def test_logout_deletion_failure_coded(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager, _ = make_manager(tmp)
            manager.login("dark.ibrahim", "correct-horse")
            with patch(
                "insta_eye.session.delete_session", return_value=False
            ):
                ok, message = manager.logout()
            self.assertFalse(ok)
            self.assertIn("[IE-6005]", message)
            self.assertIn("could not be deleted", message)

    def test_delete_saved_session_outcomes(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager, _ = make_manager(tmp)
            path = write_session(tmp)
            ok, message = manager.delete_saved_session("dark.ibrahim")
            self.assertTrue(ok)
            self.assertIn("deleted", message)
            self.assertFalse(path.exists())
            ok, message = manager.delete_saved_session("dark.ibrahim")
            self.assertTrue(ok)
            self.assertIn("was present", message)
            ok, message = manager.delete_saved_session("../evil")
            self.assertFalse(ok)
            self.assertIn("[IE-1001]", message)


class Harness:
    def __init__(self, tmp, answers=(), width=80):
        self.tmp = Path(tmp)
        self.answers = list(answers)
        self.buf = io.StringIO()
        self.old_console = ui.console
        if ui.RICH_AVAILABLE:
            from rich.console import Console

            ui.console = Console(
                file=self.buf, width=width, no_color=True,
                legacy_windows=False,
            )
        else:
            ui.console = ui.Console(file=self.buf, width=width)
        self.manager, self.loader = make_manager(tmp)
        config = Config(
            report_dir=str(self.tmp / "output"),
            session_dir=str(self.tmp),
        )
        self.app = InstaEyeApp(
            config=config,
            config_path=self.tmp / "config.json",
            session=self.manager,
            input_fn=self._input,
        )

    def _input(self, prompt=""):
        return self.answers.pop(0) if self.answers else ""

    def run_login(self):
        with patch(
            "insta_eye.app.dependency_ready", return_value=True
        ):
            self.app.login_instagram()

    def flat(self):
        text = ANSI_RE.sub("", self.buf.getvalue())
        text = text.replace("|", " ").replace("│", " ")
        return " ".join(text.split())

    def close(self):
        ui.console = self.old_console


class Module7HandlerTests(unittest.TestCase):
    def test_saved_session_delete_choice(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, answers=["2"])
            try:
                path = write_session(tmp, age_days=3)
                harness.run_login()
                out = harness.flat()
                self.assertIn("Saved session for @dark.ibrahim", out)
                self.assertIn("not verified yet", out)
                self.assertIn("deleted", out)
                self.assertFalse(path.exists())
            finally:
                harness.close()

    def test_saved_session_cancel_and_invalid_choice(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, answers=[""])
            try:
                path = write_session(tmp)
                harness.run_login()
                self.assertIn("left untouched", harness.flat())
                self.assertTrue(path.exists())
            finally:
                harness.close()
            harness = Harness(tmp, answers=["9"])
            try:
                harness.run_login()
                self.assertIn("[IE-1003]", harness.flat())
                self.assertTrue(path.exists())
            finally:
                harness.close()

    def test_saved_session_load_choice(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, answers=["1"])
            try:
                write_session(tmp)
                harness.run_login()
                out = harness.flat()
                self.assertIn("saved session", out)
                self.assertTrue(harness.manager.is_logged_in)
            finally:
                harness.close()

    def test_logged_in_status_and_logout(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, answers=["y"])
            try:
                harness.manager.login("dark.ibrahim", "correct-horse")
                path = session_file_path(Path(tmp), "dark.ibrahim")
                harness.run_login()
                out = harness.flat()
                self.assertIn("Logged in as @dark.ibrahim", out)
                self.assertIn("session saved", out)
                self.assertIn("session file deleted", out)
                self.assertFalse(path.exists())
            finally:
                harness.close()

    def test_banner_session_detail_fits_40_columns(self):
        buf = io.StringIO()
        old = ui.console
        if ui.RICH_AVAILABLE:
            from rich.console import Console

            ui.console = Console(
                file=buf, width=40, no_color=True,
                legacy_windows=False,
            )
        else:
            ui.console = ui.Console(file=buf, width=40)
        try:
            ui.show_banner(
                None,
                session_detail=(
                    "Saved session for @dark.ibrahim found "
                    "(saved 40 days ago) - not verified yet; "
                    "option 7 loads it"
                ),
            )
        finally:
            ui.console = old
        text = ANSI_RE.sub("", buf.getvalue())
        for line in text.splitlines():
            self.assertLessEqual(len(line), 40, line)
        flat = " ".join(text.replace("│", " ").replace("|", " ").split())
        self.assertIn("Saved session for @dark.ibrahim", flat)
        self.assertIn("not verified yet", flat)


if __name__ == "__main__":
    unittest.main()
