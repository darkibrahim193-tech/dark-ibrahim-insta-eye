# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Regression tests for the two user-reported INSTA EYE errors.

BUG-002: ``profile.external_url`` (an Instaloader property) raises
LoginRequiredException and crashed the whole module, because a
``getattr`` default does not catch property exceptions.
BUG-001: dependency detection said only "instaloader is not
installed. Run: pip install ..." with no interpreter awareness.

All Instagram objects are synthetic mocks; no network is used.
"""

from __future__ import annotations

import importlib.metadata
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

from insta_eye import dependencies
from insta_eye.app import InstaEyeApp
from insta_eye.config import Config
from insta_eye.errors import map_error
from insta_eye.profile import analyze_profile, profile_to_dict, safe_attr
from insta_eye.session import SessionManager


class LoginRequiredException(Exception):
    """Same class name as instaloader's, for name-based mapping."""


class TooManyRequestsException(Exception):
    pass


def raising_property(exc):
    def getter(self):
        raise exc

    return property(getter)


class FakeProfile:
    username = "target.user"
    full_name = "Target User"
    userid = 12345
    biography = "Bookings: hello@example.com"
    external_url = "https://example.com/contact"
    followers = 1000
    followees = 100
    mediacount = 42
    is_private = False
    is_verified = True
    is_business_account = False
    profile_pic_url = "https://cdn.example.com/pic.jpg"


class TestBug002RestrictedFields(unittest.TestCase):
    def test_all_fields_available(self):
        data = profile_to_dict(FakeProfile())
        self.assertEqual(data["external_url"], "https://example.com/contact")
        self.assertEqual(data["followers"], 1000)
        self.assertEqual(data["unavailable_fields"], {})

    def test_external_url_login_required_does_not_crash(self):
        # Exact user-reported failure path.
        class Restricted(FakeProfile):
            external_url = raising_property(
                LoginRequiredException("login required")
            )

        data = profile_to_dict(Restricted())
        self.assertEqual(data["external_url"], "")
        self.assertEqual(
            data["unavailable_fields"], {"external_url": "login_required"}
        )
        # Every other public field survives.
        self.assertEqual(data["username"], "target.user")
        self.assertEqual(data["biography"], "Bookings: hello@example.com")
        self.assertEqual(data["followers"], 1000)
        self.assertTrue(data["is_verified"])

    def test_multiple_fields_raise_independently(self):
        class Restricted(FakeProfile):
            biography = raising_property(LoginRequiredException("x"))
            followers = raising_property(TooManyRequestsException("429"))
            profile_pic_url = raising_property(TimeoutError("slow"))

        data = profile_to_dict(Restricted())
        self.assertEqual(data["unavailable_fields"]["biography"],
                         "login_required")
        self.assertEqual(data["unavailable_fields"]["followers"],
                         "rate_limited")
        self.assertEqual(data["unavailable_fields"]["profile_pic_url"],
                         "timeout")
        self.assertEqual(data["username"], "target.user")
        self.assertIsNone(data["followers"])

    def test_partial_profile_missing_attributes(self):
        data = profile_to_dict(SimpleNamespace(username="someone"))
        self.assertEqual(data["username"], "someone")
        self.assertEqual(data["unavailable_fields"]["external_url"],
                         "unavailable")
        self.assertIsNone(data["userid"])

    def test_private_flag_unavailable_is_unknown_not_public(self):
        class Restricted(FakeProfile):
            is_private = raising_property(LoginRequiredException("x"))

        analysis = analyze_profile(Restricted())
        self.assertEqual(analysis["account_type"], "unknown")

    def test_safe_attr_categories(self):
        class Obj:
            ok = 7
            bad = raising_property(LoginRequiredException("x"))

        self.assertEqual(safe_attr(Obj(), "ok"), (7, None))
        self.assertEqual(safe_attr(Obj(), "bad", "d"),
                         ("d", "login_required"))
        self.assertEqual(safe_attr(Obj(), "missing", "d"),
                         ("d", "unavailable"))

    def test_dict_input_round_trips_unavailable_fields(self):
        data = profile_to_dict({
            "username": "alice",
            "unavailable_fields": {"external_url": "login_required"},
        })
        self.assertEqual(data["unavailable_fields"],
                         {"external_url": "login_required"})

    def test_timeout_and_rate_limit_classification(self):
        self.assertEqual(map_error(TimeoutError("x"))[0], "timeout")
        self.assertEqual(
            map_error(TooManyRequestsException("x"))[0], "rate_limited"
        )

    def test_contact_analyzer_survives_restricted_external_url(self):
        # Module 5 end to end with a restricted external_url: bio
        # contacts are still found and nothing crashes.
        class Restricted(FakeProfile):
            external_url = raising_property(
                LoginRequiredException("login required")
            )

            def get_posts(self):
                return iter(())

        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            config = Config(report_dir=tmp, captions_scan_limit=0)
            answers = iter(["target.user", ""])
            app = InstaEyeApp(
                config=config,
                config_path=Path(tmp) / "config.json",
                session=SessionManager(Path(tmp)),
                input_fn=lambda prompt="": next(answers),
            )
            app.get_profile = lambda username: Restricted()  # type: ignore
            app.email_phone_extractor()  # must not raise
            saved = Path(tmp) / "target.user" / "public_contacts.txt"
            self.assertIn("hello@example.com", saved.read_text())
            self.assertFalse(
                (Path(tmp) / "target.user" / "emails_phones.txt").exists()
            )


class TestBug001DependencyDiagnostics(unittest.TestCase):
    def check(self, find_spec, import_fn, version_fn):
        return dependencies.check_dependency(
            "instaloader",
            find_spec_fn=find_spec,
            import_fn=import_fn,
            version_fn=version_fn,
        )

    def test_missing_dependency(self):
        result = self.check(lambda m: None, lambda m: None,
                            lambda n: "4.14")
        self.assertEqual(result["status"], "missing")

    def test_import_failure_is_not_reported_as_missing(self):
        def boom(module):
            raise ImportError("broken native dependency")

        result = self.check(lambda m: object(), boom, lambda n: "4.14")
        self.assertEqual(result["status"], "import_error")
        self.assertEqual(result["detail"], "ImportError")

    def test_version_mismatch(self):
        result = self.check(lambda m: object(), lambda m: object(),
                            lambda n: "3.0")
        self.assertEqual(result["status"], "version_mismatch")
        self.assertEqual(result["version"], "3.0")

    def test_present_and_supported(self):
        result = self.check(lambda m: object(), lambda m: object(),
                            lambda n: "4.14.2")
        self.assertEqual(result["status"], "ok")

    def test_importable_without_metadata_is_ok(self):
        def no_meta(name):
            raise importlib.metadata.PackageNotFoundError(name)

        result = self.check(lambda m: object(), lambda m: object(), no_meta)
        self.assertEqual(result["status"], "ok")

    def test_version_range_bounds(self):
        self.assertTrue(dependencies.version_in_range("4.13", "4.13", "5"))
        self.assertTrue(dependencies.version_in_range("4.14.2", "4.13", "5"))
        self.assertFalse(dependencies.version_in_range("5.0", "4.13", "5"))
        self.assertFalse(dependencies.version_in_range("4.12.9", "4.13", "5"))
        self.assertFalse(dependencies.version_in_range("", "4.13", "5"))

    def test_install_command_uses_active_interpreter(self):
        command = dependencies.install_command()
        self.assertIn("-m pip install -r requirements.txt", command)
        self.assertIn(sys.executable, command)

    def test_error_message_names_interpreter_and_exact_command(self):
        with mock.patch.object(
            dependencies, "check_dependency",
            return_value={"status": "missing", "version": None,
                          "required": ">=4.13,<5", "detail": ""},
        ):
            message = dependencies.dependency_error_message("instaloader")
        self.assertIn(sys.executable, message)
        self.assertIn("-m pip install -r requirements.txt", message)
        self.assertIn("--diagnostics", message)

    def test_diagnostics_shape(self):
        info = dependencies.diagnostics()
        self.assertEqual(info["python_executable"], sys.executable)
        names = [d["name"] for d in info["dependencies"]]
        self.assertEqual(
            names, ["instaloader", "requests", "rich", "pyfiglet"]
        )
        text = dependencies.format_diagnostics(info)
        self.assertIn("System Diagnostics", text)
        self.assertIn(sys.executable, text)


if __name__ == "__main__":
    unittest.main()
