# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Phase 10 system integration tests.

End-to-end paths with mocks/fixtures only: menu dispatch, OSINT ->
data model -> export, downloader workflow, error propagation with
stable codes, config/storage flow, backward compatibility and
platform detection. No live Instagram, no real credentials.
"""

import io
import json
import logging
import re
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from insta_eye import ui  # noqa: E402
from insta_eye.app import InstaEyeApp  # noqa: E402
from insta_eye.config import Config, load_config, save_config  # noqa: E402
from insta_eye.dependencies import detect_environment, diagnostics  # noqa: E402
from insta_eye.profile import analyze_profile, compare_profiles  # noqa: E402
from insta_eye.reports import generate_report  # noqa: E402
from insta_eye.session import SessionManager  # noqa: E402
from insta_eye.snapshots import latest_diff, load_snapshot, save_snapshot  # noqa: E402

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


def fake_profile(**overrides):
    data = dict(
        username="dark.ibrahim",
        full_name="DARK IBRAHIM",
        userid=12345,
        biography="Cyber Security Expert hello@example.com",
        external_url="https://example.com",
        followers=1000,
        followees=100,
        mediacount=25,
        is_private=False,
        is_verified=False,
        is_business_account=True,
        profile_pic_url="https://example.com/pic.jpg",
    )
    data.update(overrides)
    return SimpleNamespace(**data)


class AppFactory:
    def __init__(self, tmp, answers=()):
        self.tmp = Path(tmp)
        self.answers = list(answers)
        self.buf = io.StringIO()
        self.old_console = ui.console
        if ui.RICH_AVAILABLE:
            from rich.console import Console

            ui.console = Console(
                file=self.buf, width=80, no_color=True,
                legacy_windows=False,
            )
        else:
            ui.console = ui.Console(file=self.buf, width=80)
        session = MagicMock()
        session.is_logged_in = False
        session.logged_in_as = None
        config = Config(
            report_dir=str(self.tmp / "output"),
            session_dir=str(self.tmp),
        )
        self.app = InstaEyeApp(
            config=config,
            config_path=self.tmp / "config.json",
            session=session,
            input_fn=self._input,
        )

    def _input(self, prompt=""):
        return self.answers.pop(0) if self.answers else ""

    def output(self):
        return ANSI_RE.sub("", self.buf.getvalue())

    def close(self):
        ui.console = self.old_console


class DispatchIntegrationTests(unittest.TestCase):
    def test_every_menu_item_dispatches_and_returns(self):
        # Blank/cancel answers: every handler must run its real
        # entry path and hand control back, never crash or hang.
        for choice in [str(n) for n in range(1, 14)]:
            with tempfile.TemporaryDirectory() as tmp:
                factory = AppFactory(tmp, answers=["", "", "", "2"])
                try:
                    with patch.object(
                        InstaEyeApp, "_loader_ready", return_value=False
                    ):
                        self.assertTrue(
                            factory.app.dispatch(choice),
                            f"menu {choice} did not return to menu",
                        )
                finally:
                    factory.close()

    def test_module_failure_shows_code_and_menu_survives(self):
        class LoginRequiredException(Exception):
            pass

        with tempfile.TemporaryDirectory() as tmp:
            factory = AppFactory(tmp)
            try:
                factory.app.modules  # dispatch table builds cleanly
                with patch.object(
                    InstaEyeApp, "profile_info",
                    side_effect=LoginRequiredException("login"),
                ):
                    self.assertTrue(factory.app.dispatch("1"))
                out = factory.output()
                self.assertIn("[IE-2002]", out)
                self.assertIn("Next:", out)
            finally:
                factory.close()

    def test_invalid_choice_and_username_show_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            factory = AppFactory(
                tmp, answers=["https://example.com/x", ""]
            )
            try:
                self.assertTrue(factory.app.dispatch("42"))
                factory.app.profile_info()
                out = factory.output()
                self.assertIn("[IE-1003]", out)
                self.assertIn("[IE-1002]", out)
            finally:
                factory.close()

    def test_logging_redacts_secrets_end_to_end(self):
        stream = io.StringIO()
        handler = logging.StreamHandler(stream)
        from insta_eye.errors import SensitiveDataFilter

        handler.addFilter(SensitiveDataFilter())
        logger = logging.getLogger("insta_eye.app")
        logger.addHandler(handler)
        logger.setLevel(logging.WARNING)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                factory = AppFactory(tmp)
                try:
                    with patch.object(
                        InstaEyeApp, "profile_info",
                        side_effect=RuntimeError(
                            "token=supersecretvalue123"
                        ),
                    ):
                        factory.app.dispatch("1")
                    out = factory.output()
                finally:
                    factory.close()
        finally:
            logger.removeHandler(handler)
        self.assertNotIn("supersecretvalue123", stream.getvalue())
        self.assertNotIn("supersecretvalue123", out)
        self.assertIn("[IE-9000]", out)


class DataFlowIntegrationTests(unittest.TestCase):
    def test_osint_to_export_round_trip_all_formats(self):
        class LoginRequiredException(Exception):
            pass

        class Profile:
            username = "dark.ibrahim"
            full_name = "DARK IBRAHIM"
            userid = 1
            biography = "hello@example.com"
            followers = 10
            followees = 2
            mediacount = 3
            is_private = False
            is_verified = False
            is_business_account = False
            profile_pic_url = "https://example.com/p.jpg"

            @property
            def external_url(self):
                raise LoginRequiredException("login")

        analysis = analyze_profile(Profile())
        self.assertEqual(
            analysis["fields"]["external_url"]["availability"],
            "restricted",
        )
        with tempfile.TemporaryDirectory() as tmp:
            paths = generate_report(
                Path(tmp), "dark.ibrahim", "profile-intelligence",
                analysis, formats=("txt", "json", "csv", "html"),
                source="public profile",
            )
            self.assertEqual(len(paths), 4)
            by_ext = {p.suffix: p.read_text(encoding="utf-8")
                      for p in paths}
            envelope = json.loads(by_ext[".json"])
            self.assertEqual(envelope["target"], "@dark.ibrahim")
            self.assertEqual(
                envelope["unavailable"].get("external_url"),
                "login_required",
            )
            self.assertEqual(
                envelope["observations"], envelope["data"]
            )
            # TXT header carries the envelope timestamp, not a
            # second independently generated one.
            self.assertIn(envelope["generated_at"], by_ext[".txt"])
            self.assertIn("external_url", by_ext[".csv"])
            self.assertIn("dark.ibrahim", by_ext[".html"])

    def test_compare_timestamps_unknown_not_fabricated(self):
        result = compare_profiles(
            fake_profile(), fake_profile(username="other")
        )
        self.assertIsNone(result["collected_at"]["first"])
        # Availability metadata must not invent a collection time
        # for stored/unknown-age records.
        from insta_eye.profile import profile_fields

        fields = profile_fields(
            {"username": "x"}, collected_at=""
        )
        self.assertIsNone(fields["username"]["collected_at"])

    def test_downloader_workflow_through_module_two(self):
        with tempfile.TemporaryDirectory() as tmp:
            factory = AppFactory(tmp, answers=["dark.ibrahim"])
            try:
                meta = {
                    "path": str(Path(tmp) / "profile_pic.png"),
                    "size_kb": 1.5, "format": "png",
                    "width": 320, "height": 320,
                    "sha256": "a" * 64, "duplicate": False,
                }
                with patch.object(
                    InstaEyeApp, "get_profile",
                    return_value=fake_profile(),
                ), patch(
                    "insta_eye.app.download_image", return_value=meta
                ) as download:
                    factory.app.download_profile_pic()
                download.assert_called_once()
                kwargs = download.call_args.kwargs
                self.assertEqual(kwargs["timeout"], 30)
                self.assertEqual(kwargs["retries"], 2)
                out = factory.output()
                self.assertIn("verified", out)
                self.assertIn("SHA-256", out)
            finally:
                factory.close()

    def test_posts_download_zero_and_failure_wording(self):
        for posts, expected in (
            ([], "No posts were downloaded"),
        ):
            with tempfile.TemporaryDirectory() as tmp:
                factory = AppFactory(
                    tmp, answers=["dark.ibrahim", "5"]
                )
                try:
                    profile = fake_profile()
                    profile.get_posts = lambda: iter(posts)
                    with patch.object(
                        InstaEyeApp, "get_profile",
                        return_value=profile,
                    ):
                        factory.app.download_posts()
                    self.assertIn(expected, factory.output())
                finally:
                    factory.close()

        def boom():
            raise RuntimeError("connection reset")
            yield  # pragma: no cover

        with tempfile.TemporaryDirectory() as tmp:
            factory = AppFactory(tmp, answers=["dark.ibrahim", "5"])
            try:
                profile = fake_profile()
                profile.get_posts = boom
                with patch.object(
                    InstaEyeApp, "get_profile", return_value=profile
                ):
                    factory.app.download_posts()
                out = factory.output()
                self.assertIn("Stopped early: 0 post(s)", out)
                self.assertNotIn("Done:", out)
            finally:
                factory.close()


class ConfigStorageCompatTests(unittest.TestCase):
    def test_config_flow_env_precedence_and_old_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            # Old-style config: unknown keys ignored, missing keys
            # defaulted, values clamped.
            path.write_text(json.dumps({
                "posts_limit": 999, "unknown_key": True,
                "report_dir": str(Path(tmp) / "out"),
            }), encoding="utf-8")
            cfg = load_config(path, environ={})
            self.assertEqual(cfg.posts_limit, 50)
            cfg = load_config(
                path, environ={"INSTA_EYE_POSTS_LIMIT": "7"}
            )
            self.assertEqual(cfg.posts_limit, 7)
            saved = save_config(cfg, path)
            self.assertEqual(
                load_config(saved, environ={}).posts_limit, 7
            )

    def test_old_snapshot_and_report_fixtures_load(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "dark.ibrahim" / "snapshots"
            folder.mkdir(parents=True)
            old = {
                "captured_at": "20260101T000000Z",
                "profile": {
                    "username": "dark.ibrahim", "followers": 10,
                },
            }
            (folder / "snapshot-20260101T000000Z.json").write_text(
                json.dumps(old), encoding="utf-8"
            )
            loaded = load_snapshot(
                folder / "snapshot-20260101T000000Z.json"
            )
            self.assertEqual(loaded["profile"]["followers"], 10)
            save_snapshot(root, {
                "username": "dark.ibrahim", "followers": 12,
                "unavailable_fields": {},
            })
            diff = latest_diff(root, "dark.ibrahim")
            self.assertEqual(
                diff["field_status"]["followers"]["status"],
                "changed",
            )

    def test_session_login_accepts_profile_url(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager = SessionManager(Path(tmp))
            loader = MagicMock()
            with patch.object(
                SessionManager, "loader",
                new_callable=lambda: property(lambda self: loader),
            ), patch(
                "insta_eye.session.save_session",
                return_value=Path(tmp) / "session-dark.ibrahim",
            ):
                ok, message = manager.login(
                    "https://www.instagram.com/dark.ibrahim/",
                    "not-a-real-password",
                )
            self.assertTrue(ok, message)
            loader.login.assert_called_once_with(
                "dark.ibrahim", "not-a-real-password"
            )

    def test_platform_detection_and_diagnostics(self):
        termux = detect_environment(
            env={"TERMUX_VERSION": "0.118"},
            system="Linux", machine="aarch64", prefix="/data/x",
        )
        self.assertIn("Termux", termux["environment"])
        self.assertEqual(termux["architecture"], "arm64")
        info = diagnostics()
        self.assertIn("environment", info)
        self.assertTrue(info["dependencies"])
        roles = {d["name"]: d.get("role")
                 for d in info["dependencies"]}
        self.assertEqual(roles.get("rich"), "optional")
        self.assertEqual(roles.get("instaloader"), "required")

    def test_no_dead_duplicate_dependency_helper(self):
        import insta_eye.session as session_module

        self.assertFalse(
            hasattr(session_module, "instaloader_available")
        )


if __name__ == "__main__":
    unittest.main()
