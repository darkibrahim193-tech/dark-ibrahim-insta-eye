# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Function 05 (Public Contact Analyzer) handler tests.

Mocked profile/captions only: no live Instagram, no credentials.
Covers the public_contacts rename with legacy emails_phones.txt
left untouched and readable in module 10, caption progress with
skipped-reason counts, partial labelling on hard stops, and
txt/json/csv exports through the report envelope.
"""

import csv
import io
import json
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
from insta_eye.config import Config  # noqa: E402
from insta_eye.reports import (  # noqa: E402
    filter_reports,
    list_reports,
    search_reports,
)

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


class LoginRequiredException(Exception):
    pass


class TooManyRequestsException(Exception):
    pass


def raising_property(exc):
    def getter(self):
        raise exc

    return property(getter)


def fake_profile(posts=(), **overrides):
    data = dict(
        username="target.user",
        full_name="Target User",
        userid=12345,
        biography="Bookings ঢাকা: hello@example.com https://example.com",
        external_url="https://example.com/contact",
        followers=1000,
        followees=100,
        mediacount=42,
        is_private=False,
        is_verified=True,
        is_business_account=True,
        profile_pic_url="https://cdn.example.com/pic.jpg",
    )
    data.update(overrides)
    profile = SimpleNamespace(**data)
    profile.get_posts = lambda: iter(posts)
    return profile


def caption_post(text):
    return SimpleNamespace(caption=text)


class Harness:
    def __init__(self, tmp, answers=(), captions_limit=10, width=80):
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
            captions_scan_limit=captions_limit,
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


class PublicContactAnalyzerTests(unittest.TestCase):
    def run_handler(self, tmp, answers, profile=None, captions_limit=10):
        harness = Harness(
            tmp, answers=answers, captions_limit=captions_limit
        )
        try:
            with patch.object(
                harness.app, "get_profile",
                return_value=profile if profile is not None
                else fake_profile(),
            ) as fetch:
                harness.app.email_phone_extractor()
            return harness, fetch
        except Exception:
            harness.close()
            raise

    def user_folder(self, tmp):
        return Path(tmp) / "output" / "target.user"

    def test_happy_txt_new_name_legacy_untouched_progress(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = self.user_folder(tmp)
            folder.mkdir(parents=True)
            legacy = folder / "emails_phones.txt"
            legacy.write_text("legacy owner data\n", encoding="utf-8")
            profile = fake_profile(posts=[
                caption_post("Call +880 1712-345678 for bookings"),
                caption_post("No contacts here"),
            ])
            harness, fetch = self.run_handler(
                tmp, ["target.user", ""], profile=profile
            )
            try:
                out = harness.output()
                self.assertEqual(fetch.call_count, 1)
                self.assertIn("Caption 1/10 checked (1 scanned)", out)
                self.assertIn("Caption 2/10 checked (2 scanned)", out)
                self.assertIn("Captions: 2 scanned, 0 skipped", out)
                self.assertIn("elapsed", out)
                self.assertIn("Public link intelligence", out)
                self.assertIn("source: bio", out)
                self.assertIn("source: caption", out)
                self.assertIn("left", out)
                self.assertIn("untouched", out)
                saved = folder / "public_contacts.txt"
                self.assertTrue(saved.is_file())
                text = saved.read_text(encoding="utf-8")
                self.assertIn("hello@example.com", text)
                self.assertIn("+8801712345678", text)
                self.assertIn("source: caption", text)
                self.assertIn("2 scanned, 0 skipped", text)
                self.assertEqual(
                    legacy.read_text(encoding="utf-8"),
                    "legacy owner data\n",
                )
            finally:
                harness.close()

    def test_json_envelope_contacts_source_confidence_unicode(self):
        with tempfile.TemporaryDirectory() as tmp:
            profile = fake_profile(posts=[
                caption_post("ঢাকা office: desk@example.org"),
            ])
            harness, _ = self.run_handler(
                tmp, ["@target.user", "json"], profile=profile
            )
            try:
                saved = self.user_folder(tmp) / "public_contacts.json"
                self.assertTrue(saved.is_file())
                raw = saved.read_text(encoding="utf-8")
                payload = json.loads(raw)
                self.assertEqual(payload["schema_version"], 1)
                self.assertEqual(payload["target"], "@target.user")
                self.assertIn("public bio", payload["source"])
                self.assertIn("unavailable", payload)
                self.assertEqual(payload["warnings"], [])
                self.assertTrue(
                    any("never guessed" in item
                        for item in payload["limitations"])
                )
                observations = payload["observations"]
                contacts = {
                    item["value"]: item
                    for item in observations["contacts"]
                }
                self.assertEqual(
                    contacts["hello@example.com"]["source"], "bio"
                )
                self.assertEqual(
                    contacts["hello@example.com"]["confidence"], "high"
                )
                self.assertEqual(
                    contacts["desk@example.org"]["source"], "caption"
                )
                self.assertEqual(
                    observations["caption_scan"]["scanned"], 1
                )
                self.assertFalse(
                    observations["caption_scan"]["partial"]
                )
                self.assertNotIn("password", raw.lower())
            finally:
                harness.close()

    def test_csv_export_formula_safe(self):
        with tempfile.TemporaryDirectory() as tmp:
            profile = fake_profile(
                biography="Call +880 1712-345678",
                external_url="",
            )
            harness, _ = self.run_handler(
                tmp, ["target.user", "csv"], profile=profile,
                captions_limit=0,
            )
            try:
                saved = self.user_folder(tmp) / "public_contacts.csv"
                self.assertTrue(saved.is_file())
                raw = saved.read_text(encoding="utf-8")
                self.assertIn("report.target", raw)
                rows = list(csv.reader(io.StringIO(raw)))
                values = [row[1] for row in rows if len(row) > 1]
                # The leading + of the phone is neutralized so a
                # spreadsheet cannot treat the cell as a formula.
                self.assertIn("'+8801712345678", values)
                self.assertTrue(
                    any("source" in row[0] for row in rows if row)
                )
            finally:
                harness.close()

    def test_invalid_save_format_feedback_then_txt(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness, _ = self.run_handler(
                tmp, ["target.user", "xml", "txt"], captions_limit=0
            )
            try:
                out = harness.output()
                self.assertIn("[IE-1003] Invalid save format", out)
                self.assertTrue(
                    (self.user_folder(tmp) / "public_contacts.txt")
                    .is_file()
                )
            finally:
                harness.close()

    def test_caption_skipped_reasons_counted(self):
        class ErrorPost:
            caption = raising_property(TimeoutError("slow"))

        with tempfile.TemporaryDirectory() as tmp:
            profile = fake_profile(posts=[
                caption_post("ok desk@example.org"),
                SimpleNamespace(),  # no caption attribute
                ErrorPost(),
            ])
            harness, _ = self.run_handler(
                tmp, ["target.user", "json"], profile=profile
            )
            try:
                out = harness.output()
                self.assertIn("Captions: 1 scanned, 2 skipped", out)
                self.assertIn("unavailable: 1", out)
                self.assertIn("error: 1", out)
                saved = self.user_folder(tmp) / "public_contacts.json"
                payload = json.loads(saved.read_text(encoding="utf-8"))
                scan = payload["observations"]["caption_scan"]
                self.assertEqual(scan["scanned"], 1)
                self.assertEqual(scan["skipped"], 2)
                self.assertEqual(
                    scan["skipped_reasons"],
                    {"error": 1, "unavailable": 1},
                )
                self.assertFalse(scan["partial"])
            finally:
                harness.close()

    def test_restricted_caption_hard_stops_partial(self):
        class RestrictedPost:
            caption = raising_property(
                LoginRequiredException("login required")
            )

        with tempfile.TemporaryDirectory() as tmp:
            profile = fake_profile(posts=[
                caption_post("desk@example.org"),
                RestrictedPost(),
                caption_post("never@example.org"),
            ])
            harness, _ = self.run_handler(
                tmp, ["target.user", ""], profile=profile
            )
            try:
                out = harness.output()
                self.assertIn("[IE-2002]", out)
                self.assertIn("PARTIAL", out)
                saved = self.user_folder(tmp) / "public_contacts.txt"
                text = saved.read_text(encoding="utf-8")
                self.assertIn("PARTIAL", text)
                self.assertIn("desk@example.org", text)
                self.assertNotIn("never@example.org", text)
            finally:
                harness.close()

    def test_rate_limit_iterator_partial_labelled(self):
        def posts():
            yield caption_post("desk@example.org")
            raise TooManyRequestsException("429 too many requests")

        with tempfile.TemporaryDirectory() as tmp:
            profile = fake_profile()
            profile.get_posts = posts
            harness, _ = self.run_handler(
                tmp, ["target.user", "json"], profile=profile
            )
            try:
                out = harness.output()
                self.assertIn("[IE-3001]", out)
                self.assertIn("partial", out.lower())
                saved = self.user_folder(tmp) / "public_contacts.json"
                payload = json.loads(saved.read_text(encoding="utf-8"))
                scan = payload["observations"]["caption_scan"]
                self.assertTrue(scan["partial"])
                self.assertEqual(scan["stop_category"], "rate_limited")
                self.assertTrue(payload["warnings"])
                values = [
                    item["value"]
                    for item in payload["observations"]["contacts"]
                ]
                self.assertIn("desk@example.org", values)
            finally:
                harness.close()

    def test_restricted_external_url_unavailable_not_crash(self):
        # BUG-002 regression at handler level.
        class Restricted:
            username = "target.user"
            full_name = "Target User"
            userid = 12345
            biography = "Bookings: hello@example.com"
            external_url = raising_property(
                LoginRequiredException("login required")
            )
            followers = 1000
            followees = 100
            mediacount = 42
            is_private = False
            is_verified = True
            is_business_account = True
            profile_pic_url = "https://cdn.example.com/pic.jpg"

            def get_posts(self):
                return iter(())

        with tempfile.TemporaryDirectory() as tmp:
            harness, _ = self.run_handler(
                tmp, ["target.user", "json"], profile=Restricted()
            )
            try:
                out = harness.output()
                self.assertIn("external_url", out)
                self.assertIn("login required", out.lower())
                saved = self.user_folder(tmp) / "public_contacts.json"
                payload = json.loads(saved.read_text(encoding="utf-8"))
                self.assertEqual(
                    payload["unavailable"].get("external_url"),
                    "login_required",
                )
                values = [
                    item["value"]
                    for item in payload["observations"]["contacts"]
                ]
                self.assertIn("hello@example.com", values)
            finally:
                harness.close()

    def test_no_contacts_honest_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            profile = fake_profile(
                biography="Photographer. No contact listed.",
                external_url="",
                posts=[caption_post("Sunset over the river")],
            )
            harness, _ = self.run_handler(
                tmp, ["target.user", ""], profile=profile
            )
            try:
                out = harness.output()
                self.assertIn(
                    "No publicly listed email or phone found", out
                )
                saved = self.user_folder(tmp) / "public_contacts.txt"
                self.assertIn(
                    "None found", saved.read_text(encoding="utf-8")
                )
            finally:
                harness.close()

    def test_existing_public_contacts_never_overwritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = self.user_folder(tmp)
            folder.mkdir(parents=True)
            existing = folder / "public_contacts.txt"
            existing.write_text("owner data\n", encoding="utf-8")
            harness, _ = self.run_handler(
                tmp, ["target.user", ""], captions_limit=0
            )
            try:
                self.assertEqual(
                    existing.read_text(encoding="utf-8"), "owner data\n"
                )
                self.assertTrue(
                    (folder / "public_contacts_1.txt").is_file()
                )
            finally:
                harness.close()

    def test_blank_cancels_and_invalid_username_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness, fetch = self.run_handler(tmp, [""])
            try:
                self.assertEqual(fetch.call_count, 0)
            finally:
                harness.close()
            harness, fetch = self.run_handler(tmp, ["bad name!", ""])
            try:
                out = harness.output()
                self.assertIn("[IE-1001]", out)
                self.assertEqual(fetch.call_count, 0)
            finally:
                harness.close()

    def test_caption_limit_zero_scans_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            profile = fake_profile(posts=[
                caption_post("desk@example.org"),
            ])
            harness, _ = self.run_handler(
                tmp, ["target.user", ""], profile=profile,
                captions_limit=0,
            )
            try:
                out = harness.output()
                self.assertIn("Captions: 0 scanned, 0 skipped", out)
                saved = self.user_folder(tmp) / "public_contacts.txt"
                self.assertNotIn(
                    "desk@example.org",
                    saved.read_text(encoding="utf-8"),
                )
            finally:
                harness.close()

    def test_module10_recognizes_new_and_legacy_contact_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "output"
            folder = base / "target.user"
            folder.mkdir(parents=True)
            (folder / "emails_phones.txt").write_text(
                "legacy hello@example.com\n", encoding="utf-8"
            )
            (folder / "public_contacts.txt").write_text(
                "new desk@example.org\n", encoding="utf-8"
            )
            (folder / "public_contacts.json").write_text(
                json.dumps({"unavailable": {}}), encoding="utf-8"
            )
            (folder / "unrelated.txt").write_text(
                "not a report\n", encoding="utf-8"
            )
            names = {path.name for path in list_reports(base)}
            self.assertEqual(
                names,
                {
                    "emails_phones.txt",
                    "public_contacts.txt",
                    "public_contacts.json",
                },
            )
            found = search_reports(base, "hello@example.com")
            self.assertEqual(
                [path.name for path in found], ["emails_phones.txt"]
            )
            records = filter_reports(
                base, username="target.user",
                report_type="public-contacts",
            )
            self.assertEqual(len(records), 3)
            self.assertTrue(
                all(r["username"] == "target.user" for r in records)
            )
            json_records = filter_reports(base, fmt="json")
            self.assertEqual(len(json_records), 1)
            self.assertEqual(
                json_records[0]["availability"], "complete"
            )


if __name__ == "__main__":
    unittest.main()
