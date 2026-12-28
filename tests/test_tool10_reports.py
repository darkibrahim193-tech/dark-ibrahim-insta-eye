# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Tool 10 (Report History & Search) independent-audit tests.

Local fixtures only: no network, no credentials. Covers the
generated-layout discovery scope, owner-folder attribution,
search folding, oversized/truncated accounting, availability
shapes, listing-export sanitization and app-level honesty.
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

from insta_eye import ui  # noqa: E402
from insta_eye.app import InstaEyeApp  # noqa: E402
from insta_eye.config import Config  # noqa: E402
from insta_eye.reports import (  # noqa: E402
    filter_reports,
    filter_reports_detailed,
    generate_report,
    list_reports,
    render_listing_txt,
    report_inventory,
    report_records,
    search_reports,
    search_reports_detailed,
)

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
BIG = "a" * (5 * 1024 * 1024 + 1)


def write(base, relative, text="x"):
    path = base / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def run_history(tmp, answers, report_dir=None):
    buf = io.StringIO()
    old_console = ui.console
    if ui.RICH_AVAILABLE:
        from rich.console import Console

        ui.console = Console(
            file=buf, width=100, no_color=True, legacy_windows=False
        )
    else:
        ui.console = ui.Console(file=buf, width=100)
    answers = list(answers)
    session = MagicMock()
    session.is_logged_in = False
    session.logged_in_as = None
    config = Config(
        report_dir=str(report_dir or Path(tmp) / "output"),
        session_dir=str(tmp),
    )
    app = InstaEyeApp(
        config=config,
        config_path=Path(tmp) / "config.json",
        session=session,
        input_fn=lambda prompt="": answers.pop(0) if answers else "",
    )
    try:
        app.report_history()
    finally:
        ui.console = old_console
    text = ANSI_RE.sub("", buf.getvalue())
    text = re.sub(r"[|│┃┏┓┗┛┡┩┳┻━─]", " ", text)
    return " ".join(text.split())


class DiscoveryTests(unittest.TestCase):
    def test_only_generated_layout_is_listed(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "output"
            write(base, "alice/reports/alice-profile-20261201T000000Z.txt")
            write(base, "alice/public_contacts.txt")
            write(base, "alice/reports/nested/deep.txt")
            write(base, "reports/toplevel.txt")
            write(base, "x/y/z/public_contacts.txt")
            write(base, "alice/notreports/alice-x-20261201T000000Z.txt")
            names = {path.name for path in list_reports(base)}
            self.assertEqual(
                names,
                {"alice-profile-20261201T000000Z.txt",
                 "public_contacts.txt"},
            )

    def test_uppercase_reports_folder_and_owner_attribution(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "output"
            write(base, "mary-ann/REPORTS/mary-ann-profile-info-"
                        "20261201T000000Z.txt")
            write(base, "alice/reports/public_contacts.txt")
            records = report_records(base)
            by_name = {Path(r["path"]).name: r for r in records}
            hyphen = by_name["mary-ann-profile-info-20261201T000000Z.txt"]
            self.assertEqual(hyphen["username"], "mary-ann")
            self.assertEqual(hyphen["report_type"], "profile-info")
            self.assertEqual(
                by_name["public_contacts.txt"]["username"], "alice"
            )
            self.assertEqual(
                len(filter_reports(base, username="mary-ann")), 1
            )

    def test_invalid_stamp_not_presented_as_captured(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "output"
            write(base, "alice/reports/alice-x-20261340T999999Z.txt")
            record = report_records(base)[0]
            self.assertEqual(record["captured_at"], "")

    def test_scan_cap_reports_truncation(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "output"
            folder = base / "alice" / "reports"
            folder.mkdir(parents=True)
            for index in range(10050):
                (folder / f"f{index:05d}.txt").write_text("x")
            inventory = report_inventory(base)
            self.assertTrue(inventory["truncated"])
            self.assertLess(len(inventory["records"]), 10050)

    def test_base_status_distinguishes_missing_and_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = report_inventory(Path(tmp) / "nope")
            self.assertEqual(missing["base_status"], "missing")
            plain = Path(tmp) / "plain"
            plain.write_text("x")
            self.assertEqual(
                report_inventory(plain)["base_status"], "not_directory"
            )
            out = run_history(tmp, ["1"], report_dir=plain)
            self.assertIn("[IE-6006]", out)


class SearchTests(unittest.TestCase):
    def _seed(self, base):
        write(base, "alice/reports/alice-profile-20261201T000000Z.txt",
              "hello 123 café STRASSE")
        write(base, "alice/reports/alice-page-20261202T000000Z.html",
              "<p>Tom &amp; Jerry</p>")
        write(base, "alice/reports/alice-data-20261203T000000Z.json",
              json.dumps({"note": "café"}, ensure_ascii=True))
        write(base, "bob/public_contacts.txt", "desk@example.org")

    def test_search_folding_digits_unicode_case(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "output"
            self._seed(base)
            self.assertEqual(len(search_reports(base, "১২৩")), 1)
            self.assertEqual(len(search_reports(base, "cafe\u0301")), 2)
            self.assertEqual(len(search_reports(base, "straße")), 1)
            self.assertEqual(len(search_reports(base, "Tom & Jerry")), 1)

    def test_search_owner_folder_and_literal_keyword(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "output"
            self._seed(base)
            found = {path.name for path in search_reports(base, "bob")}
            self.assertIn("public_contacts.txt", found)
            self.assertEqual(search_reports(base, "hello.123"), [])

    def test_oversized_content_counted_not_silent(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "output"
            write(base, "alice/reports/alice-big-20261201T000000Z.txt",
                  BIG + "needlebig")
            detail = search_reports_detailed(base, "needlebig")
            self.assertEqual(detail["matches"], [])
            self.assertEqual(detail["content_skipped"], 1)
            out = run_history(tmp, ["2", "needlebig"])
            self.assertIn("searched by name only", out)

    def test_blank_keyword_rejected_in_app(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "output"
            self._seed(base)
            out = run_history(tmp, ["2", "   "])
            self.assertIn("[IE-1003] Enter a search keyword", out)
            self.assertNotIn("Search results", out)


class AvailabilityFilterTests(unittest.TestCase):
    def test_availability_shapes_and_strict_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "output"
            write(base, "alice/reports/alice-a-20261201T000000Z.json",
                  json.dumps({"unavailable": ["bio"]}))
            write(base, "alice/reports/alice-b-20261202T000000Z.json",
                  json.dumps({"unavailable": {},
                              "data": {"unavailable_fields":
                                       {"bio": "x"}}}))
            write(base, "alice/reports/alice-c-20261203T000000Z.json",
                  '{"unavailable": {"bio": NaN}}')
            inventory = report_inventory(base)
            self.assertEqual(inventory["skipped"], 1)
            self.assertEqual(
                {r["availability"] for r in inventory["records"]},
                {"has_unavailable"},
            )

    def test_username_url_and_type_spacing_filters(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "output"
            generate_report(base, "alice", "profile-intelligence",
                            {"followers": 1}, formats=("json",),
                            timestamp="20261201T000000Z")
            out = run_history(
                tmp,
                ["3", "https://instagram.com/alice/",
                 "profile intelligence", "", "", "n", ""],
            )
            self.assertIn("Filtered reports (1)", out)

    def test_duplicates_unchecked_counted(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "output"
            write(base, "bob/reports/bob-a-20261201T000000Z.txt", BIG)
            write(base, "bob/reports/bob-b-20261202T000000Z.txt", BIG)
            detail = filter_reports_detailed(base, duplicates_only=True)
            self.assertEqual(detail["records"], [])
            self.assertEqual(detail["duplicates_unchecked"], 2)
            out = run_history(tmp, ["3", "", "", "", "", "y"])
            self.assertIn("could not be checked for duplicates", out)

    def test_equal_timestamps_deterministic_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "output"
            first = write(base, "dave/reports/dave-a-20261201T000000Z.txt")
            second = write(base, "dave/reports/dave-b-20261201T000000Z.txt")
            for path in (first, second):
                os.utime(path, (2000000000, 2000000000))
            listed = [path.name for path in list_reports(base)]
            filtered = [
                Path(r["path"]).name for r in filter_reports(base)
            ]
            self.assertEqual(listed, filtered)


class ListingExportTests(unittest.TestCase):
    def test_listing_txt_no_escapes_or_forged_lines(self):
        record = {
            "username": "alice",
            "report_type": "x\n9. @evil fake",
            "format": "txt",
            "availability": "legacy",
            "modified_at": "2026",
            "size_bytes": 1,
            "path": "/tmp/a\n10. fake \x1b[31mRED",
        }
        text = render_listing_txt(
            [record], {"keyword": "a\nCriteria: forged"}
        )
        self.assertNotIn("\x1b", text)
        self.assertNotIn("\n9. @evil", text)
        self.assertNotIn("\n10. fake", text)
        self.assertNotIn("\nCriteria: forged", text)


if __name__ == "__main__":
    unittest.main()
