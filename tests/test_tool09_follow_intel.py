# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Tool 09 (Followers / Following Intelligence) audit tests.

Local list files only: no network, no credentials. Covers BOM and
UTF-16 decoding, honest invalid-reason categories, JSON value
typing, module 6 envelope metadata (partial/capped/swapped/count),
CSV delimiter and header variants, profile-URL rows, bounded
parsing, and handler warnings for swapped/identical/empty lists
plus partial-export cleanup.
"""

import io
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from insta_eye import compare, ui  # noqa: E402
from insta_eye.app import InstaEyeApp  # noqa: E402
from insta_eye.compare import read_username_file_detailed  # noqa: E402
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


def write(tmp, name, data):
    path = Path(tmp) / name
    if isinstance(data, bytes):
        path.write_bytes(data)
    else:
        path.write_text(data, encoding="utf-8")
    return path


class ReaderAuditTests(unittest.TestCase):
    def test_bom_all_formats_and_utf16(self):
        with tempfile.TemporaryDirectory() as tmp:
            txt = write(tmp, "a.txt", b"\xef\xbb\xbfalice\nbob\n")
            self.assertEqual(
                read_username_file_detailed(txt)["usernames"],
                ["alice", "bob"],
            )
            csv_path = write(
                tmp, "a.csv",
                b"\xef\xbb\xbfusername,note\nalice,x\n",
            )
            detail = read_username_file_detailed(csv_path)
            self.assertEqual(detail["usernames"], ["alice"])
            self.assertEqual(detail["invalid_entries"], 0)
            json_path = write(tmp, "a.json", b'\xef\xbb\xbf["alice"]')
            self.assertEqual(
                read_username_file_detailed(json_path)["usernames"],
                ["alice"],
            )
            utf16 = write(
                tmp, "u.txt", "alice\nbob\n".encode("utf-16")
            )
            self.assertEqual(
                read_username_file_detailed(utf16)["usernames"],
                ["alice", "bob"],
            )

    def test_invalid_reason_categories_honest(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write(
                tmp, "a.txt", "al!ce\n.dotted\na..b\n../bad\n"
            )
            detail = read_username_file_detailed(path)
            self.assertEqual(
                detail["invalid_reasons"]["invalid characters"], 1
            )
            self.assertEqual(
                detail["invalid_reasons"]["dot placement"], 2
            )
            self.assertEqual(
                detail["invalid_reasons"]["path separators"], 1
            )

    def test_json_non_username_values_counted_invalid(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write(tmp, "a.json", json.dumps([
                42, True, None, 4.5, ["nested"],
                {"name": "bob"}, {"user": "carol"},
                {"username": "dave"}, {"other": "erin"},
            ]))
            detail = read_username_file_detailed(path)
            self.assertEqual(
                detail["usernames"], ["42", "bob", "carol", "dave"]
            )
            self.assertEqual(
                detail["invalid_reasons"]["not a username value"], 5
            )

    def test_envelope_metadata_and_warnings_surfaced(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write(tmp, "followers.json", json.dumps({
                "followers": ["shadowed"],
                "observations": {
                    "list": "following",
                    "partial": True,
                    "capped": True,
                    "count": 5,
                    "reported_count": 100,
                    "usernames": ["alice", "bob"],
                },
            }))
            detail = read_username_file_detailed(path)
            self.assertEqual(detail["usernames"], ["alice", "bob"])
            self.assertEqual(detail["metadata"]["list"], "following")
            joined = " ".join(detail["warnings"])
            self.assertIn("partial", joined)
            self.assertIn("cap", joined)
            self.assertIn("declares 5", joined)

    def test_reported_count_gap_warning(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write(tmp, "a.json", json.dumps({
                "observations": {
                    "list": "followers",
                    "count": 1,
                    "reported_count": 100,
                    "usernames": ["alice"],
                },
            }))
            detail = read_username_file_detailed(path)
            self.assertIn(
                "reported 100", " ".join(detail["warnings"])
            )

    def test_csv_delimiters_and_header_variants(self):
        with tempfile.TemporaryDirectory() as tmp:
            semi = write(tmp, "s.csv", "username;note\nalice;x\n")
            self.assertEqual(
                read_username_file_detailed(semi)["usernames"],
                ["alice"],
            )
            tab = write(tmp, "t.csv", "id\tUser Name\n1\talice\n")
            self.assertEqual(
                read_username_file_detailed(tab)["usernames"],
                ["alice"],
            )
            at = write(tmp, "at.csv", "@username\nalice\n")
            self.assertEqual(
                read_username_file_detailed(at)["usernames"],
                ["alice"],
            )

    def test_profile_url_and_quoted_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write(
                tmp, "a.txt",
                "https://www.instagram.com/Alice/\n"
                '"bob"\ninstagram.com/carol\n',
            )
            self.assertEqual(
                read_username_file_detailed(path)["usernames"],
                ["alice", "bob", "carol"],
            )

    def test_row_bound_enforced_while_parsing(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write(tmp, "many.csv", "a\n" * 50)
            with patch.object(compare, "MAX_LIST_ROWS", 10):
                with self.assertRaises(ValueError) as ctx:
                    read_username_file_detailed(path)
            self.assertIn("rows", str(ctx.exception))
            jpath = write(tmp, "many.json", json.dumps(["a"] * 50))
            with patch.object(compare, "MAX_LIST_ROWS", 10):
                with self.assertRaises(ValueError):
                    read_username_file_detailed(jpath)


class HandlerAuditTests(unittest.TestCase):
    def test_swapped_and_partial_warnings_in_preview(self):
        with tempfile.TemporaryDirectory() as tmp:
            followers = write(tmp, "followers.json", json.dumps({
                "observations": {
                    "list": "following", "partial": True,
                    "usernames": ["alice", "bob"],
                },
            }))
            following = write(tmp, "following.txt", "bob\ncarol\n")
            harness = run_handler(
                tmp, [str(followers), str(following), "n"]
            )
            out = harness.output()
            self.assertIn("may be swapped", out)
            self.assertIn("partial", out)

    def test_same_file_and_quoted_paths_warn(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write(tmp, "list.txt", "alice\nbob\n")
            harness = run_handler(
                tmp, [f'"{path}"', f'"{path}"', "n"]
            )
            self.assertIn("same file", harness.output())

    def test_both_empty_stops_before_save(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = write(tmp, "a.txt", "../bad\n")
            second = write(tmp, "b.txt", "\n")
            harness = run_handler(tmp, [str(first), str(second)])
            out = harness.output()
            self.assertIn("Neither list", out)
            self.assertFalse((Path(tmp) / "output").exists())

    def test_one_empty_warns_but_can_continue(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = write(tmp, "a.txt", "alice\n")
            second = write(tmp, "b.txt", "\n")
            harness = run_handler(
                tmp, [str(first), str(second), "", "alice", "n"]
            )
            out = harness.output()
            self.assertIn("no valid usernames", out)
            self.assertIn("Fans 1", out)

    def test_partial_export_set_cleaned_on_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = write(tmp, "a.txt", "alice\nbob\n")
            second = write(tmp, "b.txt", "bob\ncarol\n")
            real_export = compare.export_usernames
            calls = {"count": 0}

            def flaky(path, names, fmt):
                calls["count"] += 1
                if calls["count"] == 3:
                    raise OSError("disk full")
                return real_export(path, names, fmt)

            with patch(
                "insta_eye.app.export_usernames", side_effect=flaky
            ):
                harness = run_handler(
                    tmp, [str(first), str(second), "", "alice"]
                )
            self.assertIn("Could not save reports", harness.output())
            folder = Path(tmp) / "output" / "alice"
            leftovers = [
                p.name for p in folder.iterdir() if p.is_file()
            ] if folder.exists() else []
            self.assertEqual(leftovers, [])


if __name__ == "__main__":
    unittest.main()
