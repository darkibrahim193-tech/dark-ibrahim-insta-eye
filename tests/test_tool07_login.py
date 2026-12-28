# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Tool 07 (Login to Instagram) independent-audit regression tests.

Mocked loader only: no live Instagram, no real credentials. Every
secret-shaped value below is a synthetic placeholder, and several
tests assert those placeholders never appear in messages.
"""

import os
import stat
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from insta_eye.session import (  # noqa: E402
    SessionManager,
    normalize_two_factor_code,
    save_session,
    session_file_path,
)

MARKER = "synthetic-session-content"


class LoginException(Exception):
    pass


class TooManyRequestsException(Exception):
    pass


class FakeContext:
    def __init__(self):
        self.is_logged_in = False
        self.username = None
        self.logout_fails = False

    def log_out(self):
        if self.logout_fails:
            raise RuntimeError("synthetic logout failure")
        self.is_logged_in = False
        self.username = None


class FakeLoader:
    def __init__(self):
        self.context = FakeContext()
        self.login_error = None
        self.load_error = None
        self.loaded_as = None
        self.code_sent = None
        self.save_writes = MARKER
        self.save_error = None
        self.load_username_override = None
        self.login_noop = False

    def login(self, username, password):
        if self.login_error is not None:
            raise self.login_error
        if self.login_noop:
            return
        self.context.is_logged_in = True
        self.context.username = username

    def two_factor_login(self, code):
        self.code_sent = code
        self.context.is_logged_in = True

    def save_session_to_file(self, filename=None):
        if self.save_writes is not None:
            Path(filename).write_text(self.save_writes, encoding="utf-8")
        if self.save_error is not None:
            raise self.save_error

    def load_session_from_file(self, username, filename=None):
        self.loaded_as = username
        if self.load_error is not None:
            raise self.load_error
        self.context.is_logged_in = True
        self.context.username = (
            self.load_username_override or username
        )


def make_manager(tmp):
    loader = FakeLoader()
    return (
        SessionManager(Path(tmp), loader_factory=lambda: loader),
        loader,
    )


def write_session(tmp, username="dark.ibrahim", content=MARKER):
    path = session_file_path(Path(tmp), username)
    path.write_text(content, encoding="utf-8")
    return path


class NormalizationTests(unittest.TestCase):
    def test_saved_session_url_username_normalized(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager, loader = make_manager(tmp)
            write_session(tmp)
            ok, message = manager.try_saved_session(
                "https://www.instagram.com/Dark.Ibrahim/"
            )
            self.assertTrue(ok)
            self.assertEqual(loader.loaded_as, "dark.ibrahim")
            self.assertEqual(manager.username, "dark.ibrahim")
            self.assertIn("@dark.ibrahim", message)
            self.assertNotIn("instagram.com", message)

    def test_delete_saved_url_username_normalized(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager, _ = make_manager(tmp)
            path = write_session(tmp)
            ok, message = manager.delete_saved_session(
                "https://instagram.com/Dark.Ibrahim"
            )
            self.assertTrue(ok)
            self.assertIn("@dark.ibrahim deleted", message)
            self.assertFalse(path.exists())

    def test_two_factor_any_script_digits(self):
        self.assertEqual(normalize_two_factor_code("১২৩৪৫৬"), "123456")
        self.assertEqual(normalize_two_factor_code("123-456"), "123456")
        self.assertEqual(normalize_two_factor_code("123 456"), "123456")
        self.assertIsNone(normalize_two_factor_code("12345²"))
        self.assertIsNone(normalize_two_factor_code("12345"))
        with tempfile.TemporaryDirectory() as tmp:
            manager, loader = make_manager(tmp)
            ok, _ = manager.two_factor_login("dark.ibrahim", "১২৩৪৫৬")
            self.assertTrue(ok)
            self.assertEqual(loader.code_sent, "123456")


class ErrorSafetyTests(unittest.TestCase):
    def test_raw_exception_text_never_in_login_message(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager, loader = make_manager(tmp)
            loader.login_error = LoginException(
                "failed synthetic-bare-value"
            )
            ok, message = manager.login("dark.ibrahim", "synthetic-pass")
            self.assertFalse(ok)
            self.assertIn("[IE-5004]", message)
            self.assertNotIn("synthetic-bare-value", message)
            self.assertNotIn("synthetic-pass", message)

    def test_rate_limited_saved_load_stops_without_password(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager, loader = make_manager(tmp)
            write_session(tmp)
            loader.load_error = TooManyRequestsException("429")
            password_asked = []

            def password_fn(prompt=""):
                password_asked.append(prompt)
                return "synthetic-pass"

            ok, message = manager.interactive_login(
                input_fn=lambda prompt="": "dark.ibrahim",
                password_fn=password_fn,
            )
            self.assertFalse(ok)
            self.assertIn("[IE-3001]", message)
            self.assertEqual(password_asked, [])

    def test_expired_saved_load_message_has_no_raw_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager, loader = make_manager(tmp)
            write_session(tmp)
            loader.load_error = LoginException(
                "synthetic-bare-value"
            )
            ok, message = manager.try_saved_session("dark.ibrahim")
            self.assertFalse(ok)
            self.assertIn("[IE-5003]", message)
            self.assertNotIn("synthetic-bare-value", message)

    def test_login_noop_is_not_reported_as_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager, loader = make_manager(tmp)
            loader.login_noop = True
            ok, message = manager.login("dark.ibrahim", "synthetic-pass")
            self.assertFalse(ok)
            self.assertIn("[IE-5004]", message)
            self.assertFalse(
                session_file_path(Path(tmp), "dark.ibrahim").exists()
            )

    def test_partial_login_cleared_after_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager, loader = make_manager(tmp)

            def partial(username, password):
                loader.context.is_logged_in = True
                loader.context.username = username
                raise LoginException("synthetic failure")

            loader.login = partial
            ok, _ = manager.login("dark.ibrahim", "synthetic-pass")
            self.assertFalse(ok)
            self.assertFalse(manager.is_logged_in)


class SessionFileTests(unittest.TestCase):
    def test_failed_save_preserves_previous_session(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager, loader = make_manager(tmp)
            path = write_session(tmp, content="previous-valid")
            loader.save_writes = "partial"
            loader.save_error = OSError("synthetic save failure")
            with self.assertRaises(OSError):
                save_session(loader, Path(tmp), "dark.ibrahim")
            self.assertEqual(
                path.read_text(encoding="utf-8"), "previous-valid"
            )
            leftovers = [
                p.name for p in Path(tmp).iterdir()
                if ".tmp-" in p.name
            ]
            self.assertEqual(leftovers, [])
            self.assertFalse(manager.is_logged_in)

    def test_empty_save_rejected_and_previous_kept(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, loader = make_manager(tmp)
            path = write_session(tmp, content="previous-valid")
            loader.save_writes = ""
            with self.assertRaises(OSError):
                save_session(loader, Path(tmp), "dark.ibrahim")
            self.assertEqual(
                path.read_text(encoding="utf-8"), "previous-valid"
            )

    @unittest.skipUnless(os.name == "posix", "POSIX permissions only")
    def test_save_replaces_symlink_and_locks_permissions(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, loader = make_manager(tmp)
            target = Path(tmp) / "elsewhere"
            target.write_text("target-content", encoding="utf-8")
            path = session_file_path(Path(tmp), "dark.ibrahim")
            path.symlink_to(target)
            save_session(loader, Path(tmp), "dark.ibrahim")
            self.assertFalse(path.is_symlink())
            self.assertEqual(
                target.read_text(encoding="utf-8"), "target-content"
            )
            self.assertEqual(
                stat.S_IMODE(path.stat().st_mode), 0o600
            )

    @unittest.skipUnless(os.name == "posix", "POSIX permissions only")
    def test_unlocked_permissions_reported_honestly(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager, loader = make_manager(tmp)
            real_save = loader.save_session_to_file

            def save_and_loosen(filename=None):
                real_save(filename)
                os.chmod(filename, 0o644)

            loader.save_session_to_file = save_and_loosen
            with patch(
                "insta_eye.session.secure_session_file",
                return_value=False,
            ):
                ok, message = manager.login(
                    "dark.ibrahim", "synthetic-pass"
                )
            self.assertTrue(ok)
            self.assertIn("owner-only", message)
            self.assertNotIn("saved securely", message)

    def test_empty_session_not_reported_as_saved(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager, _ = make_manager(tmp)
            write_session(tmp, content="")
            self.assertEqual(manager.session_status()["state"], "none")
            ok, message = manager.try_saved_session("dark.ibrahim")
            self.assertFalse(ok)
            self.assertIn("[IE-5003]", message)

    def test_future_session_time_flagged(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager, _ = make_manager(tmp)
            path = write_session(tmp)
            future = time.time() + 10 * 86400
            os.utime(path, (future, future))
            status = manager.session_status()
            self.assertTrue(status["future"])
            self.assertIsNone(status["age_text"])
            self.assertIn("future", manager.status_line())
            self.assertIn("device clock", manager.status_line())

    def test_crowded_folder_still_finds_session(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager, _ = make_manager(tmp)
            for index in range(250):
                (Path(tmp) / f"a{index:04d}.txt").write_text(
                    "x", encoding="utf-8"
                )
            write_session(tmp)
            status = manager.session_status()
            self.assertEqual(status["state"], "saved_unverified")
            self.assertEqual(status["username"], "dark.ibrahim")

    def test_wrong_account_session_refused_and_cleared(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager, loader = make_manager(tmp)
            write_session(tmp)
            loader.load_username_override = "other.account"
            ok, message = manager.try_saved_session("dark.ibrahim")
            self.assertFalse(ok)
            self.assertIn("[IE-5003]", message)
            self.assertIn("different account", message)
            self.assertFalse(manager.is_logged_in)
            self.assertIsNone(manager.username)


class LogoutTests(unittest.TestCase):
    def test_logout_failure_reported_honestly(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager, loader = make_manager(tmp)
            manager.login("dark.ibrahim", "synthetic-pass")
            path = session_file_path(Path(tmp), "dark.ibrahim")
            loader.context.logout_fails = True
            ok, message = manager.logout()
            self.assertFalse(ok)
            self.assertIn("[IE-5004]", message)
            self.assertIn("exit INSTA EYE", message)
            self.assertFalse(path.exists())
            self.assertTrue(manager.is_logged_in)

    def test_logout_invalid_context_username_no_crash(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager, loader = make_manager(tmp)
            _ = manager.loader  # a real login creates the loader
            loader.context.is_logged_in = True
            loader.context.username = "../evil"
            ok, message = manager.logout()
            self.assertTrue(ok)
            self.assertIn("logged out", message)
            self.assertFalse(manager.is_logged_in)

    def test_delete_saved_while_logged_in_warns(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager, _ = make_manager(tmp)
            manager.login("dark.ibrahim", "synthetic-pass")
            ok, message = manager.delete_saved_session("dark.ibrahim")
            self.assertTrue(ok)
            self.assertIn("deleted", message)
            self.assertIn("still logged in", message)
            self.assertTrue(manager.is_logged_in)


if __name__ == "__main__":
    unittest.main()
