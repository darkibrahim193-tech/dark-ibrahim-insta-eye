# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Function 10 (Report History & Search) tests.

Local fixture report directories only: no network. Covers
paginated listing (next/previous/end/invalid navigation),
search, filters (username/type/format/keyword/availability
including legacy), listing export to txt/json with collision
safety, honest empty states, corrupted JSON skipped with a
count, symlinked reports never followed, and the bounded scan.
"""

import io
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from insta_eye import reports, ui  # noqa: E402
from insta_eye.app import InstaEyeApp  # noqa: E402
from insta_eye.config import Config  # noqa: E402
from insta_eye.reports import (  # noqa: E402
    filter_reports,
    generate_report,
    report_inventory,
    report_records,
)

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


def run_history(tmp, answers, width=100):
    harness = Harness(tmp, answers=answers, width=width)
    try:
        harness.app.report_history()
        return harness.output()
    finally:
        harness.close()


def seed_reports(base, count=1, username="alice", data=None,
                 formats=("json",), title="profile-intelligence"):
    paths = []
    for index in range(count):
        paths.extend(generate_report(
            base, username, title,
            data if data is not None else {"followers": index},
            formats=formats,
            timestamp=f"202612{index + 1:02d}T000000Z",
        ))
    return paths


class PaginationTests(unittest.TestCase):
    def test_pagination_next_prev_end_and_invalid(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "output"
            seed_reports(base, count=25)
            out = run_history(
                tmp, ["1", "x", "p", "n", "n", "p", "q", "n"]
            )
            self.assertIn("Page 1/2", out)
            self.assertIn("Page 2/2", out)
            self.assertIn("25 report(s)", out)
            self.assertIn("[IE-1003] Invalid page navigation", out)
            self.assertIn("Already on the first page", out)
            self.assertIn("Already on the last page", out)
            # Export declined: nothing written.
            self.assertFalse((base / "report-listing.txt").exists())

    def test_pagination_blank_finishes_and_40_cols(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "output"
            seed_reports(base, count=21)
            harness = Harness(tmp, answers=["1", "", ""], width=40)
            try:
                harness.app.report_history()
                raw = ANSI_RE.sub("", harness.buf.getvalue())
            finally:
                harness.close()
            self.assertIn("Page 1/2", raw)
            for line in raw.splitlines():
                self.assertLessEqual(len(line), 44, line)

    def test_single_page_no_navigation_prompt(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "output"
            seed_reports(base, count=3)
            # Only choice + export answer consumed.
            out = run_history(tmp, ["1", ""])
            self.assertIn("Page 1/1", out)
            self.assertIn("3 report(s)", out)


class SearchFilterTests(unittest.TestCase):
    def _seed_mixed(self, base):
        seed_reports(
            base, count=1, username="alice",
            data={"unavailable_fields": {"bio": "login_required"}},
            formats=("json", "txt"),
        )
        seed_reports(
            base, count=1, username="bob", data={"links": []},
            formats=("json",), title="public-information",
        )
        # Legacy report: valid JSON without availability metadata.
        folder = base / "carol" / "reports"
        folder.mkdir(parents=True)
        (folder / "carol-profile-info-20260101T000000Z.json").write_text(
            json.dumps({"data": {"followers": 5}}), encoding="utf-8"
        )
        # Legacy contact exports, new and old names.
        user_folder = base / "dave"
        user_folder.mkdir(parents=True)
        (user_folder / "emails_phones.txt").write_text(
            "legacy needleword@example.com\n", encoding="utf-8"
        )
        (user_folder / "public_contacts.txt").write_text(
            "new desk@example.org\n", encoding="utf-8"
        )

    def test_search_by_keyword_content(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "output"
            self._seed_mixed(base)
            out = run_history(tmp, ["2", "needleword", ""])
            self.assertIn("Search results (1)", out)
            self.assertIn("emails_phones.txt", out)
            self.assertIn("[legacy]", out)

    def test_filter_username_type_format(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "output"
            self._seed_mixed(base)
            out = run_history(
                tmp, ["3", "@alice", "profile", "json", "", "n", ""]
            )
            self.assertIn("Filtered reports (1)", out)
            self.assertIn("[has_unavailable]", out)

    def test_filter_availability_legacy_and_alias(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "output"
            self._seed_mixed(base)
            legacy = filter_reports(base, availability="legacy")
            alias = filter_reports(base, availability="unknown")
            self.assertEqual(
                {r["path"] for r in legacy},
                {r["path"] for r in alias},
            )
            names = {Path(r["path"]).name for r in legacy}
            self.assertIn(
                "carol-profile-info-20260101T000000Z.json", names
            )
            self.assertIn("emails_phones.txt", names)
            self.assertIn("public_contacts.txt", names)
            complete = filter_reports(base, availability="complete")
            self.assertEqual(len(complete), 1)
            self.assertEqual(complete[0]["username"], "bob")
            out = run_history(
                tmp, ["3", "", "", "", "legacy", "n", ""]
            )
            self.assertIn("[legacy]", out)
            self.assertNotIn("[unknown]", out)

    def test_invalid_filter_inputs_coded(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "output"
            self._seed_mixed(base)
            out = run_history(tmp, ["3", "", "", "pdf", "", "n"])
            self.assertIn("[IE-1003] Format filter", out)
            out = run_history(tmp, ["3", "", "", "", "bogus", "n"])
            self.assertIn("[IE-1003] Availability filter", out)
            out = run_history(tmp, ["3", "", "", "", "", "maybe"])
            self.assertIn("[IE-1003] Duplicates filter", out)
            out = run_history(tmp, ["2", "x" * 201])
            self.assertIn("[IE-1003] Search keyword is too long", out)


class ListingExportTests(unittest.TestCase):
    def test_export_txt_and_collision(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "output"
            seed_reports(base, count=2)
            (base / "report-listing.txt").write_text(
                "existing\n", encoding="utf-8"
            )
            out = run_history(tmp, ["1", "y", ""])
            self.assertIn("Listing exported:", out)
            # Existing file untouched; numbered name used.
            self.assertEqual(
                (base / "report-listing.txt").read_text(
                    encoding="utf-8"
                ),
                "existing\n",
            )
            exported = base / "report-listing_1.txt"
            self.assertTrue(exported.is_file())
            text = exported.read_text(encoding="utf-8")
            self.assertIn("Reports: 2", text)
            self.assertIn("@alice", text)
            self.assertIn("legacy", text)
            # The listing itself is not picked up as a report.
            self.assertEqual(len(report_records(base)), 2)

    def test_export_json_envelope_metadata_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "output"
            seed_reports(
                base, count=1,
                data={"secret_note": "needleword-content"},
            )
            out = run_history(
                tmp, ["3", "alice", "", "json", "", "n", "y", "json"]
            )
            self.assertIn("Listing exported:", out)
            payload = json.loads(
                (base / "report-listing.json").read_text(
                    encoding="utf-8"
                )
            )
            self.assertEqual(payload["schema_version"], 1)
            self.assertEqual(payload["target"], "report listing")
            self.assertEqual(payload["source"], "local report history")
            observations = payload["observations"]
            self.assertEqual(observations["count"], 1)
            self.assertEqual(
                observations["criteria"]["username"], "alice"
            )
            record = observations["reports"][0]
            self.assertEqual(record["availability"], "complete")
            # Metadata only: report contents never leak in.
            self.assertNotIn(
                "needleword-content", json.dumps(payload)
            )

    def test_export_invalid_format_reprompts(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "output"
            seed_reports(base, count=1)
            out = run_history(tmp, ["1", "y", "csv", "txt"])
            self.assertIn("[IE-1003] Invalid save format", out)
            self.assertTrue((base / "report-listing.txt").is_file())


class RobustnessTests(unittest.TestCase):
    def test_empty_dir_honest_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = run_history(tmp, ["1"])
            self.assertIn("No reports found", out)
            out = run_history(tmp, ["2", "anything"])
            self.assertIn("No reports match that keyword", out)
            out = run_history(tmp, ["3", "alice", "", "", "", "n"])
            self.assertIn("No reports match those filters", out)

    def test_corrupted_json_skipped_with_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "output"
            seed_reports(base, count=1)
            folder = base / "alice" / "reports"
            (folder / "alice-broken-20261205T000000Z.json").write_text(
                "{not json", encoding="utf-8"
            )
            (folder / "alice-list-20261206T000000Z.json").write_text(
                "[1, 2, 3]", encoding="utf-8"
            )
            inventory = report_inventory(base)
            self.assertEqual(inventory["skipped"], 2)
            self.assertEqual(len(inventory["records"]), 1)
            out = run_history(tmp, ["1", ""])
            self.assertIn("2 unreadable report file(s) skipped", out)

    def test_symlink_report_not_followed(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "output"
            seed_reports(base, count=1)
            outside = Path(tmp) / "outside.json"
            outside.write_text(
                json.dumps({"unavailable": {}}), encoding="utf-8"
            )
            link = (
                base / "alice" / "reports"
                / "alice-linked-20261207T000000Z.json"
            )
            try:
                os.symlink(outside, link)
            except (OSError, NotImplementedError):
                self.skipTest("symlinks unavailable")
            records = report_records(base)
            self.assertEqual(len(records), 1)
            self.assertNotIn("linked", records[0]["path"])

    def test_bounded_scan_preserved(self):
        # The scan cap stays in place so huge trees stay bounded.
        source = Path(reports.__file__).read_text(encoding="utf-8")
        self.assertIn("scanned < 10000", source)
        self.assertIn("entry.is_symlink()", source)


if __name__ == "__main__":
    unittest.main()
