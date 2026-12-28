# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Tool 13 (Configuration Manager) independent-audit tests.

Temp dirs only; the owner's real config is never touched.
"""

import io
import json
import os
import re
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from insta_eye import ui  # noqa: E402
from insta_eye.app import InstaEyeApp  # noqa: E402
from insta_eye.config import (  # noqa: E402
    Config,
    backup_config,
    config_status,
    list_config_backups,
    load_config,
    read_config_file,
    restore_config,
    save_config,
    validate_backup,
)

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


class Harness:
    def __init__(self, tmp, answers=(), config=None):
        self.tmp = Path(tmp)
        self.answers = list(answers)
        self.buf = io.StringIO()
        self.old_console = ui.console
        if ui.RICH_AVAILABLE:
            from rich.console import Console

            ui.console = Console(
                file=self.buf, width=100, no_color=True,
                legacy_windows=False,
            )
        else:
            ui.console = ui.Console(file=self.buf, width=100)
        session = MagicMock()
        session.is_logged_in = False
        session.logged_in_as = None
        session.session_dir = Path(tmp) / "session"
        self.session = session
        config = config or Config(
            report_dir=str(self.tmp / "output"),
            session_dir=str(self.tmp / "session"),
        )
        self.app = InstaEyeApp(
            config=config,
            config_path=self.tmp / "config.json",
            session=session,
            input_fn=lambda prompt="": (
                self.answers.pop(0) if self.answers else ""
            ),
        )

    def output(self):
        text = ANSI_RE.sub("", self.buf.getvalue())
        text = re.sub(r"[|│┃┏┓┗┛┡┩┳┻━─]", " ", text)
        return " ".join(text.split())

    def close(self):
        ui.console = self.old_console


class LoadSaveTests(unittest.TestCase):
    def test_unknown_preserved_secret_dropped_schema_written(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(json.dumps({
                "posts_limit": 9,
                "future_key": "keepme",
                "api_token": "SECRETVAL",
            }), encoding="utf-8")
            save_config(load_config(path, environ={}), path)
            raw = path.read_text(encoding="utf-8")
            data = json.loads(raw)
            self.assertEqual(data["future_key"], "keepme")
            self.assertEqual(data["schema_version"], 1)
            self.assertNotIn("api_token", data)
            self.assertNotIn("SECRETVAL", raw)

    def test_bom_and_utf16_configs_load(self):
        with tempfile.TemporaryDirectory() as tmp:
            bom = Path(tmp) / "bom.json"
            bom.write_bytes(b'\xef\xbb\xbf{"posts_limit": 9}')
            self.assertEqual(load_config(bom, environ={}).posts_limit, 9)
            u16 = Path(tmp) / "u16.json"
            u16.write_bytes('{"posts_limit": 8}'.encode("utf-16"))
            self.assertEqual(load_config(u16, environ={}).posts_limit, 8)

    def test_duplicate_and_nan_and_nonobject_are_corrupt(self):
        with tempfile.TemporaryDirectory() as tmp:
            dup = Path(tmp) / "dup.json"
            dup.write_text(
                '{"posts_limit": 9, "posts_limit": 3}',
                encoding="utf-8",
            )
            state = read_config_file(dup)
            self.assertEqual(state.duplicate_keys, ["posts_limit"])
            for text in ('{"posts_limit": NaN}', "[1,2]", ""):
                bad = Path(tmp) / "bad.json"
                bad.write_text(text, encoding="utf-8")
                self.assertEqual(read_config_file(bad).status, "corrupt")
                self.assertEqual(
                    load_config(bad, environ={}), Config()
                )

    def test_strict_validate_rejects_silent_changes(self):
        self.assertTrue(Config(posts_limit=12.9).validate())
        self.assertTrue(Config(posts_limit="12").validate())
        self.assertTrue(Config(report_dir="a\x1b[31m").validate())
        self.assertEqual(Config(log_level=" debug ").validate(), [])
        self.assertEqual(
            Config(log_level=" debug ").normalized().log_level,
            "DEBUG",
        )
        self.assertEqual(
            load_config(
                Path("/nonexistent/x.json"),
                environ={"INSTA_EYE_LOG_LEVEL": " debug "},
            ).log_level,
            "DEBUG",
        )

    def test_corrupt_file_preserved_before_save(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text("{corrupt owner data", encoding="utf-8")
            save_config(Config(posts_limit=12), path)
            self.assertEqual(
                json.loads(path.read_text())["posts_limit"], 12
            )
            preserved = list(Path(tmp).glob("config-corrupt-*.json"))
            self.assertEqual(len(preserved), 1)
            self.assertIn(
                "corrupt owner data",
                preserved[0].read_text(encoding="utf-8"),
            )

    def test_symlink_refused_and_not_replaced(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "real.json"
            target.write_text('{"posts_limit": 9}', encoding="utf-8")
            link = Path(tmp) / "config.json"
            try:
                link.symlink_to(target)
            except (OSError, NotImplementedError):
                self.skipTest("symlinks unavailable")
            self.assertEqual(
                load_config(link, environ={}), Config()
            )
            with self.assertRaises(ValueError):
                save_config(Config(), link)
            self.assertTrue(link.is_symlink())
            self.assertIn("9", target.read_text(encoding="utf-8"))

    def test_digest_guard_blocks_concurrent_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            save_config(Config(posts_limit=9), path)
            digest = read_config_file(path).digest
            save_config(Config(posts_limit=10), path)
            with self.assertRaises(ValueError):
                save_config(
                    Config(posts_limit=11), path,
                    expected_digest=digest,
                )
            self.assertEqual(
                load_config(path, environ={}).posts_limit, 10
            )

    def test_saved_file_owner_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text("{}", encoding="utf-8")
            os.chmod(path, 0o666)
            save_config(Config(), path)
            if os.name == "posix":
                self.assertEqual(
                    stat.S_IMODE(path.stat().st_mode), 0o600
                )

    def test_newer_schema_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(
                '{"schema_version": 99, "posts_limit": 9}',
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                save_config(Config(), path)
            self.assertIn("99", path.read_text(encoding="utf-8"))


class BackupRestoreTests(unittest.TestCase):
    def test_backup_excludes_secrets_and_restores(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(json.dumps({
                "posts_limit": 21, "future_key": 1,
                "password": "SECRETVAL",
            }), encoding="utf-8")
            backup, excluded = backup_config(path)
            self.assertEqual(excluded, ["password"])
            self.assertNotIn(
                "SECRETVAL", backup.read_text(encoding="utf-8")
            )
            save_config(Config(posts_limit=5), path)
            _, preserved = restore_config(backup, path)
            self.assertIsNotNone(preserved)
            loaded = load_config(path, environ={})
            self.assertEqual(loaded.posts_limit, 21)
            self.assertEqual(
                read_config_file(path).unknown["future_key"], 1
            )

    def test_invalid_backup_rejected_nothing_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            save_config(Config(posts_limit=9), path)
            bad = Path(tmp) / "config-backup-bad.json"
            bad.write_text(
                '{"posts_limit": 999}', encoding="utf-8"
            )
            _, problems = validate_backup(bad)
            self.assertTrue(problems)
            with self.assertRaises(ValueError):
                restore_config(bad, path)
            self.assertEqual(
                load_config(path, environ={}).posts_limit, 9
            )

    def test_backup_without_file_and_listing(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            backup, _ = backup_config(path, config=Config())
            self.assertTrue(backup.exists())
            self.assertIn(backup, list_config_backups(path))
            status = config_status(path, environ={})
            self.assertEqual(status["file_status"], "missing")
            self.assertEqual(status["backup_count"], 1)


class ManagerUiTests(unittest.TestCase):
    def test_env_value_not_baked_into_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(
                json.dumps({"posts_limit": 6}), encoding="utf-8"
            )
            cfg = Config(
                report_dir=str(Path(tmp) / "output"),
                session_dir=str(Path(tmp) / "session"),
                posts_limit=9,  # effective value from env
            )
            harness = Harness(
                tmp, answers=["1", "log_level", "DEBUG", "y"],
                config=cfg,
            )
            try:
                with patch.dict(
                    os.environ,
                    {"INSTA_EYE_POSTS_LIMIT": "9"},
                    clear=False,
                ):
                    harness.app.configuration_manager()
                saved = json.loads(path.read_text(encoding="utf-8"))
                self.assertEqual(saved["posts_limit"], 6)
                self.assertEqual(saved["log_level"], "DEBUG")
                self.assertEqual(harness.app.config.posts_limit, 9)
            finally:
                harness.close()

    def test_external_change_to_other_setting_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(json.dumps({
                "posts_limit": 33, "follower_cap": 777,
            }), encoding="utf-8")
            harness = Harness(
                tmp, answers=["1", "log_level", "DEBUG", "y"]
            )
            try:
                harness.app.configuration_manager()
                saved = json.loads(path.read_text(encoding="utf-8"))
                self.assertEqual(saved["posts_limit"], 33)
                self.assertEqual(saved["follower_cap"], 777)
            finally:
                harness.close()

    def test_cancel_and_strict_number_and_key_case(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(
                tmp, answers=["1", "POSTS_LIMIT", "১২", "n"]
            )
            try:
                harness.app.configuration_manager()
                self.assertIn("Change cancelled", harness.output())
                self.assertFalse(
                    (Path(tmp) / "config.json").exists()
                )
            finally:
                harness.close()
            for value in ("1_0", "+7", "12.0"):
                harness = Harness(
                    tmp, answers=["1", "posts_limit", value]
                )
                try:
                    harness.app.configuration_manager()
                    self.assertIn(
                        "needs a number", harness.output(), value
                    )
                finally:
                    harness.close()

    def test_backup_restore_reset_flow(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(
                json.dumps({"posts_limit": 42}), encoding="utf-8"
            )
            harness = Harness(tmp, answers=["2"])
            try:
                harness.app.configuration_manager()
                self.assertIn("backup saved", harness.output())
            finally:
                harness.close()
            save_config(Config(posts_limit=5), path)
            harness = Harness(tmp, answers=["3", "১", "y"])
            try:
                harness.app.configuration_manager()
                out = harness.output()
                self.assertIn("restored", out)
                self.assertIn("preserved", out)
                self.assertEqual(harness.app.config.posts_limit, 42)
            finally:
                harness.close()
            harness = Harness(tmp, answers=["4", "y"])
            try:
                harness.app.configuration_manager()
                out = harness.output()
                self.assertIn("Reset would change", out)
                self.assertIn("posts_limit: 42 -> 5", out)
                self.assertIn("Recovery backup", out)
                self.assertEqual(harness.app.config.posts_limit, 5)
            finally:
                harness.close()

    def test_session_and_logging_apply(self):
        with tempfile.TemporaryDirectory() as tmp:
            new_session = str(Path(tmp) / "new-session")
            harness = Harness(
                tmp,
                answers=["1", "session_dir", new_session, "y", "n"],
            )
            try:
                harness.app.configuration_manager()
                self.assertEqual(
                    harness.session.session_dir, Path(new_session)
                )
            finally:
                harness.close()
            harness = Harness(
                tmp, answers=["1", "log_level", "ERROR", "y"]
            )
            try:
                with patch(
                    "insta_eye.app.setup_logging"
                ) as setup:
                    harness.app.configuration_manager()
                setup.assert_called_with("ERROR")
            finally:
                harness.close()


if __name__ == "__main__":
    unittest.main()
