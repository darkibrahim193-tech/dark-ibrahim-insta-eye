# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Function 09 (Followers / Following Intelligence) tests.

Local list files only: no network. Covers format guidance and the
TXT/CSV/JSON parsers, invalid-row accounting by reason, the
row-count preview with confirm/cancel, duplicate counting and the
optional duplicates export (txt/json/csv through the report
envelope), collision-safe main exports, malformed/oversized/
symlink/missing inputs with stable codes, and a 100k-row timing
check.
"""

import io
import json
import re
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from insta_eye import compare, ui  # noqa: E402
from insta_eye.app import InstaEyeApp  # noqa: E402
from insta_eye.compare import (  # noqa: E402
    read_username_file,
    read_username_file_detailed,
)
from insta_eye.config import Config  # noqa: E402

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


class Harness:
    def __init__(self, tmp, answers=(), width=100):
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
        text = ANSI_RE.sub("", self.buf.getvalue())
        text = re.sub(r"[|│┃┏┓┗┛┡┩┳┻━─]", " ", text)
        return " ".join(text.split())

    def close(self):
        ui.console = self.old_console


def run_handler(tmp, answers):
    harness = Harness(tmp, answers=answers)
    try:
        harness.app.follow_intelligence()
    finally:
        harness.close()
    return harness


class DetailedReaderTests(unittest.TestCase):
    def test_txt_counts_duplicates_invalid_and_blank(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "followers.txt"
            path.write_text(
                "alice\nBob\nalice\n\n../bad\n"
                + "a" * 31 + "\n.dotted\n",
                encoding="utf-8",
            )
            detail = read_username_file_detailed(path)
            self.assertEqual(detail["format"], "txt")
            self.assertEqual(detail["usernames"], ["alice", "bob"])
            self.assertEqual(detail["total_rows"], 6)
            self.assertEqual(detail["blank_rows"], 1)
            self.assertEqual(detail["valid_entries"], 3)
            self.assertEqual(detail["unique_entries"], 2)
            self.assertEqual(detail["duplicate_entries"], 1)
            self.assertEqual(detail["duplicates"], {"alice": 2})
            self.assertEqual(detail["invalid_entries"], 3)
            self.assertEqual(
                detail["invalid_reasons"]["path separators"], 1
            )
            self.assertEqual(
                detail["invalid_reasons"]["longer than 30 characters"],
                1,
            )
            self.assertEqual(
                detail["invalid_reasons"]["dot placement"], 1
            )
            self.assertEqual(read_username_file(path), ["alice", "bob"])

    def test_csv_username_column_anywhere_and_first_column(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            named = base / "named.csv"
            named.write_text(
                "id,username,note\n1,carol,x\n2,dave,y\n2,dave,z\n",
                encoding="utf-8",
            )
            detail = read_username_file_detailed(named)
            self.assertEqual(detail["format"], "csv")
            self.assertEqual(detail["usernames"], ["carol", "dave"])
            self.assertEqual(detail["duplicate_entries"], 1)

            plain = base / "plain.csv"
            plain.write_text("erin\nfrank\n", encoding="utf-8")
            self.assertEqual(
                read_username_file(plain), ["erin", "frank"]
            )

    def test_json_list_object_and_envelope(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            listed = base / "list.json"
            listed.write_text(
                json.dumps(["gina", {"username": "henry"}, "GINA", 42]),
                encoding="utf-8",
            )
            detail = read_username_file_detailed(listed)
            self.assertEqual(detail["format"], "json")
            self.assertEqual(detail["usernames"], ["gina", "henry", "42"])
            self.assertEqual(detail["duplicate_entries"], 1)

            envelope = base / "envelope.json"
            envelope.write_text(
                json.dumps({
                    "observations": {"usernames": ["ivan", "judy"]},
                }),
                encoding="utf-8",
            )
            self.assertEqual(
                read_username_file(envelope), ["ivan", "judy"]
            )

    def test_symlink_missing_malformed_and_oversized_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            real = base / "real.txt"
            real.write_text("alice\n", encoding="utf-8")
            link = base / "link.txt"
            try:
                link.symlink_to(real)
            except (OSError, NotImplementedError):
                self.skipTest("symlinks unavailable")
            with self.assertRaises(ValueError) as ctx:
                read_username_file_detailed(link)
            self.assertIn("symlink", str(ctx.exception))

            with self.assertRaises(ValueError):
                read_username_file_detailed(base / "missing.txt")

            bad = base / "bad.json"
            bad.write_text("{not json", encoding="utf-8")
            with self.assertRaises(ValueError):
                read_username_file_detailed(bad)

            big = base / "big.txt"
            big.write_text("alice\nbob\ncarol\n", encoding="utf-8")
            with patch.object(compare, "MAX_LIST_FILE_BYTES", 4):
                with self.assertRaises(ValueError) as ctx:
                    read_username_file_detailed(big)
            self.assertIn("larger than", str(ctx.exception))

            with patch.object(compare, "MAX_LIST_ROWS", 2):
                with self.assertRaises(ValueError) as ctx:
                    read_username_file_detailed(big)
            self.assertIn("rows", str(ctx.exception))

    def test_100k_rows_read_and_compare_timing(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            followers = base / "followers.txt"
            following = base / "following.txt"
            followers.write_text(
                "\n".join(f"user{i}" for i in range(100000)) + "\n",
                encoding="utf-8",
            )
            following.write_text(
                "\n".join(
                    f"user{i}" for i in range(50000, 150000)
                ) + "\n",
                encoding="utf-8",
            )
            start = time.perf_counter()
            first = read_username_file_detailed(followers)
            second = read_username_file_detailed(following)
            from insta_eye.compare import compare_follow_lists

            result = compare_follow_lists(
                first["usernames"], second["usernames"]
            )
            elapsed = time.perf_counter() - start
            self.assertEqual(result["mutual_count"], 50000)
            self.assertEqual(result["non_followers_count"], 50000)
            self.assertEqual(result["fans_count"], 50000)
            # Generous bound: measured ~0.6s on the build host;
            # this guards against accidental quadratic behaviour.
            self.assertLess(elapsed, 10.0)


class FollowIntelligenceHandlerTests(unittest.TestCase):
    def _write_pair(self, tmp):
        base = Path(tmp)
        followers = base / "followers.txt"
        following = base / "following.txt"
        followers.write_text(
            "alice\nbob\ncarol\nalice\n../bad\n", encoding="utf-8"
        )
        following.write_text("bob\ncarol\ndave\n", encoding="utf-8")
        return followers, following

    def test_happy_preview_result_and_collision_safe_exports(self):
        with tempfile.TemporaryDirectory() as tmp:
            followers, following = self._write_pair(tmp)
            existing = Path(tmp) / "output" / "alice" / "mutual.txt"
            existing.parent.mkdir(parents=True)
            existing.write_text("keep me\n", encoding="utf-8")
            harness = run_handler(tmp, [
                str(followers), str(following), "", "alice", "n",
            ])
            out = harness.output()
            self.assertIn("TXT one username per line", out)
            self.assertIn("List preview", out)
            self.assertIn("Followers duplicates 1", out)
            self.assertIn("Followers invalid 1", out)
            self.assertIn("Mutual 2", out)
            self.assertIn("Non-followers 1", out)
            self.assertIn("Fans 1", out)
            self.assertIn("they don't follow back", out)
            self.assertIn("Duplicates (followers) 1", out)
            self.assertIn("Invalid skipped (followers) 1", out)
            folder = Path(tmp) / "output" / "alice"
            self.assertEqual(
                existing.read_text(encoding="utf-8"), "keep me\n"
            )
            self.assertEqual(
                (folder / "mutual_1.txt").read_text(encoding="utf-8"),
                "bob\ncarol\n",
            )
            for name in ("mutual", "non_followers", "fans"):
                for fmt in ("txt", "json", "csv"):
                    self.assertTrue(
                        any(folder.glob(f"{name}*.{fmt}")), (name, fmt)
                    )
            reports = list(
                (folder / "reports").glob("alice-follow-intelligence-*")
            )
            self.assertEqual(len(reports), 4)
            payload = json.loads(
                next(
                    p for p in reports if p.suffix == ".json"
                ).read_text(encoding="utf-8")
            )
            observations = payload["observations"]
            self.assertEqual(
                observations["duplicates"]["followers"]
                ["duplicate_entries"],
                1,
            )
            self.assertEqual(
                observations["inputs"]["followers"]["invalid_entries"],
                1,
            )
            self.assertFalse((folder / "duplicates.txt").exists())

    def test_preview_cancel_saves_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            followers, following = self._write_pair(tmp)
            harness = run_handler(tmp, [
                str(followers), str(following), "maybe", "n",
            ])
            out = harness.output()
            self.assertIn("[IE-1003]", out)
            self.assertIn("Comparison cancelled", out)
            self.assertFalse((Path(tmp) / "output").exists())

    def test_duplicates_export_json_envelope(self):
        with tempfile.TemporaryDirectory() as tmp:
            followers, following = self._write_pair(tmp)
            harness = run_handler(tmp, [
                str(followers), str(following), "y", "alice",
                "y", "json",
            ])
            out = harness.output()
            self.assertIn("Duplicates list saved", out)
            path = Path(tmp) / "output" / "alice" / "duplicates.json"
            payload = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(payload["tool"], "DARK IBRAHIM INSTA EYE")
            self.assertEqual(payload["target"], "@alice")
            self.assertEqual(
                payload["observations"]["followers_duplicates"],
                {"alice": 2},
            )

    def test_duplicates_export_csv_formula_guard_and_txt(self):
        with tempfile.TemporaryDirectory() as tmp:
            followers, following = self._write_pair(tmp)
            run_handler(tmp, [
                str(followers), str(following), "", "alice",
                "y", "csv",
            ])
            csv_text = (
                Path(tmp) / "output" / "alice" / "duplicates.csv"
            ).read_text(encoding="utf-8")
            self.assertIn("report.title", csv_text)
            self.assertIn("followers_duplicates.alice", csv_text)

            run_handler(tmp, [
                str(followers), str(following), "", "alice",
                "y", "",
            ])
            txt_text = (
                Path(tmp) / "output" / "alice" / "duplicates.txt"
            ).read_text(encoding="utf-8")
            self.assertIn("alice x2", txt_text)
            self.assertIn("Following duplicates:", txt_text)

    def test_blank_and_missing_paths_coded(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = run_handler(tmp, ["", ""])
            self.assertIn("[IE-1003]", harness.output())
            self.assertIn("Both file paths are needed", harness.output())

            harness = run_handler(tmp, [
                str(Path(tmp) / "missing.txt"),
                str(Path(tmp) / "also-missing.txt"),
            ])
            out = harness.output()
            self.assertIn("[IE-1003]", out)
            self.assertIn("Could not read list files", out)

    def test_malformed_json_and_symlink_coded(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            bad = base / "bad.json"
            bad.write_text("{nope", encoding="utf-8")
            good = base / "good.txt"
            good.write_text("alice\n", encoding="utf-8")
            harness = run_handler(tmp, [str(bad), str(good)])
            self.assertIn("[IE-1003]", harness.output())
            self.assertIn("invalid JSON", harness.output())

            link = base / "link.txt"
            try:
                link.symlink_to(good)
            except (OSError, NotImplementedError):
                self.skipTest("symlinks unavailable")
            harness = run_handler(tmp, [str(link), str(good)])
            self.assertIn("[IE-1003]", harness.output())
            self.assertIn("symlink", harness.output())


if __name__ == "__main__":
    unittest.main()
