# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Config, session safety and error mapping tests (mocks only)."""

import json
import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

from insta_eye.config import Config, load_config, save_config
from insta_eye.errors import map_error
from insta_eye.session import (
    SessionManager,
    delete_session,
    save_session,
    session_file_path,
)


class ConfigTests(unittest.TestCase):
    def test_defaults_are_valid(self):
        self.assertEqual(Config().validate(), [])

    def test_save_and_load_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            save_config(Config(follower_cap=2500, log_level="info"), path)
            loaded = load_config(path)
            self.assertEqual(loaded.follower_cap, 2500)
            self.assertEqual(loaded.log_level, "INFO")
            raw = json.loads(path.read_text(encoding="utf-8"))
            self.assertNotIn("password", raw)

    def test_missing_and_corrupt_config_give_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(load_config(Path(tmp) / "nope.json"), Config())
            bad = Path(tmp) / "config.json"
            bad.write_text("{not json", encoding="utf-8")
            self.assertEqual(load_config(bad), Config())

    def test_invalid_values_normalized(self):
        cfg = Config(follower_cap=0, posts_limit=999, log_level="LOUD").normalized()
        self.assertEqual(cfg.follower_cap, 1)
        self.assertEqual(cfg.posts_limit, 50)
        self.assertEqual(cfg.log_level, "WARNING")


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

    def login(self, username, password):
        if password != "correct-horse":
            raise BadCredentialsException("bad password")
        self.context.is_logged_in = True
        self.context.username = username

    def two_factor_login(self, code):
        self.context.is_logged_in = True

    def save_session_to_file(self, filename=None):
        Path(filename).write_text("synthetic-session", encoding="utf-8")

    def load_session_from_file(self, username, filename=None):
        content = Path(filename).read_text(encoding="utf-8")
        if content != "synthetic-session":
            raise ConnectionException("401 login required")
        self.context.is_logged_in = True
        self.context.username = username


class BadCredentialsException(Exception):
    pass


class ConnectionException(Exception):
    pass


class SessionTests(unittest.TestCase):
    def make_manager(self, tmp):
        loader = FakeLoader()
        manager = SessionManager(Path(tmp), loader_factory=lambda: loader)
        return manager, loader

    def test_login_saves_session_with_0600(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager, _ = self.make_manager(tmp)
            ok, _ = manager.login("dark.ibrahim", "correct-horse")
            self.assertTrue(ok)
            path = session_file_path(Path(tmp), "dark.ibrahim")
            self.assertTrue(path.is_file())
            if os.name == "posix":
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)

    def test_wrong_password_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager, _ = self.make_manager(tmp)
            ok, message = manager.login("dark.ibrahim", "wrong")
            self.assertFalse(ok)
            self.assertIn("Wrong username or password", message)

    def test_saved_session_reload_and_logout_deletes_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager, _ = self.make_manager(tmp)
            manager.login("dark.ibrahim", "correct-horse")
            path = session_file_path(Path(tmp), "dark.ibrahim")
            self.assertTrue(path.is_file())
            ok, message = manager.logout()
            self.assertTrue(ok)
            self.assertIn("deleted", message)
            self.assertFalse(path.exists())
            self.assertFalse(manager.is_logged_in)

    def test_expired_session_reported_clearly(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager, _ = self.make_manager(tmp)
            path = session_file_path(Path(tmp), "dark.ibrahim")
            path.write_text("expired-junk", encoding="utf-8")
            ok, message = manager.try_saved_session("dark.ibrahim")
            self.assertFalse(ok)
            self.assertIn("expired or invalid", message)

    def test_delete_session_and_path_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            loader = MagicMock()
            loader.save_session_to_file.side_effect = (
                lambda filename: Path(filename).write_text("x", encoding="utf-8")
            )
            path = save_session(loader, Path(tmp), "dark.ibrahim")
            self.assertTrue(delete_session(Path(tmp), "dark.ibrahim"))
            self.assertFalse(path.exists())
            with self.assertRaises(ValueError):
                session_file_path(Path(tmp), "../evil")


def make_exc(name, message=""):
    return type(name, (Exception,), {})(message)


class ErrorMappingTests(unittest.TestCase):
    def test_categories(self):
        cases = {
            "ProfileNotExistsException": "not_found",
            "PrivateProfileNotFollowedException": "private",
            "LoginRequiredException": "login_required",
            "QueryReturnedForbiddenException": "forbidden",
            "TooManyRequestsException": "rate_limited",
            "BadCredentialsException": "bad_credentials",
            "TwoFactorAuthRequiredException": "two_factor",
        }
        for name, category in cases.items():
            self.assertEqual(map_error(make_exc(name))[0], category, name)

    def test_rate_limit_text_and_guidance(self):
        category, message = map_error(make_exc("ConnectionException", "429"))
        self.assertEqual(category, "rate_limited")
        self.assertIn("Wait", message)

    def test_checkpoint_guidance(self):
        category, message = map_error(
            make_exc("LoginException", "checkpoint_required")
        )
        self.assertEqual(category, "checkpoint")
        self.assertIn("This was me", message)
        self.assertIn("Never share", message)

    def test_connection_and_timeout(self):
        self.assertEqual(map_error(ConnectionError("down"))[0], "connection")
        self.assertEqual(map_error(TimeoutError("slow"))[0], "timeout")
        self.assertEqual(
            map_error(make_exc("ConnectionException", "401 login"))[0],
            "session_expired",
        )


if __name__ == "__main__":
    unittest.main()
