# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Tool 05 (Public Contact Analyzer) independent-audit tests.

Mocked profile/captions only: no live Instagram, no credentials.
Covers extraction accuracy (ranges, prices, addresses and other
look-alikes are not phones; adjacent and landline numbers are
reported whole), one number in national/international form
merging with every source, digit scripts, publicly listed
WhatsApp links, bounded scanning of hostile text, and coded
output-folder failures.
"""

import io
import re
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from insta_eye import ui  # noqa: E402
from insta_eye.analysis import analyze_links  # noqa: E402
from insta_eye.app import InstaEyeApp  # noqa: E402
from insta_eye.config import Config  # noqa: E402
from insta_eye.extract import (  # noqa: E402
    Contact,
    extract_contacts,
    extract_links,
    extract_phones,
    merge_contacts,
)

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


def values(text):
    return [c.value for c in extract_phones(text)]


class PhoneAccuracyTests(unittest.TestCase):
    def test_lookalikes_are_not_phones(self):
        for text in (
            "Price 1000-2000 taka only",
            "Offer 500-1000 BDT",
            "Price 10000-20000 taka",
            "Working 2016-2026 years",
            "Open 10.30-20.30 daily",
            "Server 192.168.001.001 local",
            "Total 12345.67 taka",
            "Call 555-0123",
        ):
            self.assertEqual(values(text), [], text)

    def test_landline_numbers_reported_whole(self):
        self.assertEqual(values("Office 02-9612345"), ["029612345"])
        self.assertEqual(values("Office (02) 9612345"), ["029612345"])
        self.assertEqual(values("Call +999 1234567"), ["+9991234567"])

    def test_adjacent_numbers_both_reported(self):
        self.assertEqual(
            values("Call 01712 345678 01812 345678"),
            ["01712345678", "01812345678"],
        )
        self.assertEqual(
            values("Call 01712-345678 01812-345678"),
            ["01712345678", "01812345678"],
        )

    def test_same_number_two_forms_merges(self):
        contacts = extract_phones(
            "Call 01712-345678 or +880 1712-345678"
        )
        self.assertEqual(len(contacts), 1)
        self.assertEqual(contacts[0].value, "+8801712345678")
        self.assertEqual(contacts[0].confidence, "high")
        contacts = extract_phones(
            "880 1712-345678 then +880 1712-345678"
        )
        self.assertEqual([c.value for c in contacts], ["+8801712345678"])

    def test_identifier_contexts_are_not_phones(self):
        self.assertEqual(values("#01712345678"), [])
        self.assertEqual(values("@01712345678"), [])
        contacts = extract_contacts("mail user01712345678@example.com")
        self.assertEqual([c.kind for c in contacts], ["email"])

    def test_whatsapp_link_number_is_listed_contact(self):
        contacts = extract_phones("Chat https://wa.me/8801712345678")
        self.assertEqual([c.value for c in contacts], ["+8801712345678"])
        self.assertEqual(contacts[0].confidence, "high")
        contacts = extract_phones(
            "https://api.whatsapp.com/send?phone=8801712345678&text=hi"
        )
        self.assertEqual([c.value for c in contacts], ["+8801712345678"])

    def test_digit_scripts_normalize_and_dedupe(self):
        self.assertEqual(values("Call ০১৭১২-৩৪৫৬৭৮"), ["01712345678"])
        self.assertEqual(
            values("Call +٨٨٠ ١٧١٢-٣٤٥٦٧٨"), ["+8801712345678"]
        )
        self.assertEqual(values("Call ０１７１２３４５６７８"), ["01712345678"])
        contacts = extract_phones("০১৭১২-৩৪৫৬৭৮ / 01712-345678")
        self.assertEqual(len(contacts), 1)

    def test_international_prefix_validation(self):
        self.assertEqual(values("Call +0 1234-5678"), [])
        self.assertEqual(values("Call +880 1234"), [])
        contacts = extract_phones("Call 00880 1712-345678")
        self.assertEqual([c.value for c in contacts], ["+8801712345678"])
        self.assertEqual(contacts[0].confidence, "high")

    def test_year_or_date_before_number(self):
        self.assertEqual(
            values("joined 2026 12 27, call 01712 345678"),
            ["01712345678"],
        )
        self.assertEqual(
            values("since 2026 call 01712-345678"), ["01712345678"]
        )

    def test_grouped_international_formats_still_work(self):
        self.assertEqual(values("Call 020 7946 0958"), ["02079460958"])
        self.assertEqual(values("Call (202) 555-0123"), ["2025550123"])
        self.assertEqual(values("Call 202.555.0123"), ["2025550123"])


class EmailAndLinkTests(unittest.TestCase):
    def test_overlong_local_part_rejected_not_truncated(self):
        self.assertEqual(
            extract_contacts("a" * 65 + "@example.com"), []
        )
        contacts = extract_contacts("a" * 64 + "@example.com")
        self.assertEqual(len(contacts), 1)

    def test_hostile_text_scans_in_bounded_time(self):
        started = time.monotonic()
        self.assertEqual(extract_contacts("a." * 50000), [])
        self.assertEqual(extract_contacts("https://" + "a" * 90000), [])
        self.assertLess(time.monotonic() - started, 5.0)

    def test_contacts_capped_per_text(self):
        text = " ".join(f"user{i}@example.com" for i in range(500))
        self.assertLessEqual(len(extract_contacts(text)), 200)

    def test_link_parentheses_balanced(self):
        links = extract_links(
            "see (https://example.com/a_(b)) and https://example.com/x)."
        )
        self.assertEqual(
            [link["url"] for link in links],
            ["https://example.com/a_(b)", "https://example.com/x"],
        )

    def test_link_control_characters_rejected(self):
        self.assertEqual(
            extract_links("https://example.com/\x1b[31mRED"), []
        )

    def test_malformed_link_original_sanitized_and_bounded(self):
        summary = analyze_links([
            {"url": "https://example.com/\x1b[31m" + "a" * 900,
             "source": "bio"},
        ])
        self.assertEqual(summary["malformed_count"], 1)
        original = summary["malformed"][0]["original"]
        self.assertNotIn("\x1b", original)
        self.assertLessEqual(len(original), 500)


class MergeContactsTests(unittest.TestCase):
    def test_sources_merge_with_best_form(self):
        merged = merge_contacts([
            Contact("01712345678", "phone", "medium",
                    "publicly listed in bio; grouped digit pattern",
                    "bio"),
            Contact("+8801712345678", "phone", "high",
                    "publicly listed in caption; international format",
                    "caption"),
            Contact("hello@example.com", "email", "high",
                    "publicly listed in bio, valid email format", "bio"),
            Contact("hello@example.com", "email", "high",
                    "publicly listed in caption, valid email format",
                    "caption"),
        ])
        self.assertEqual(len(merged), 2)
        phone = [c for c in merged if c.kind == "phone"][0]
        self.assertEqual(phone.value, "+8801712345678")
        self.assertEqual(phone.source, "bio, caption")
        email = [c for c in merged if c.kind == "email"][0]
        self.assertEqual(email.source, "bio, caption")


class Harness:
    def __init__(self, tmp, answers=(), report_dir=None):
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
        config = Config(
            report_dir=report_dir or str(self.tmp / "output"),
            session_dir=str(self.tmp),
            captions_scan_limit=10,
        )
        self.app = InstaEyeApp(
            config=config,
            config_path=self.tmp / "config.json",
            session=MagicMock(is_logged_in=False),
            input_fn=self._input,
        )

    def _input(self, prompt=""):
        return self.answers.pop(0) if self.answers else ""

    def output(self):
        return ANSI_RE.sub("", self.buf.getvalue())

    def close(self):
        ui.console = self.old_console


def fake_profile(bio, posts=(), external_url=""):
    profile = SimpleNamespace(
        username="target.user", full_name="Target User", userid=12345,
        biography=bio, external_url=external_url, followers=1000,
        followees=100, mediacount=42, is_private=False,
        is_verified=False, is_business_account=True,
        profile_pic_url="",
    )
    profile.get_posts = lambda: iter(posts)
    return profile


class HandlerTests(unittest.TestCase):
    def run_handler(self, tmp, answers, profile, report_dir=None):
        harness = Harness(tmp, answers=answers, report_dir=report_dir)
        try:
            with patch.object(
                harness.app, "get_profile", return_value=profile
            ):
                harness.app.email_phone_extractor()
            return harness
        except Exception:
            harness.close()
            raise

    def test_output_folder_failure_is_coded_not_raised(self):
        with tempfile.TemporaryDirectory() as tmp:
            blocker = Path(tmp) / "blocker"
            blocker.write_text("x", encoding="utf-8")
            harness = self.run_handler(
                tmp, ["target.user", "txt"],
                fake_profile("hello@example.com"),
                report_dir=str(blocker),
            )
            try:
                self.assertIn("[IE-", harness.output())
            finally:
                harness.close()

    def test_same_number_bio_and_caption_listed_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = self.run_handler(
                tmp, ["target.user", "txt"],
                fake_profile(
                    "Call 01712-345678",
                    posts=[SimpleNamespace(
                        caption="WhatsApp +880 1712-345678"
                    )],
                ),
            )
            try:
                saved = (
                    Path(tmp) / "output" / "target.user"
                    / "public_contacts.txt"
                ).read_text(encoding="utf-8")
                self.assertEqual(saved.count("phone:"), 1)
                self.assertIn("+8801712345678", saved)
                self.assertIn("source: bio, caption", saved)
            finally:
                harness.close()

    def test_csv_export_has_no_terminal_escapes(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = self.run_handler(
                tmp, ["target.user", "csv"],
                fake_profile(
                    "see https://example.com/\x1b[31mRED "
                    "call +880 1712-345678"
                ),
            )
            try:
                saved = (
                    Path(tmp) / "output" / "target.user"
                    / "public_contacts.csv"
                ).read_bytes()
                self.assertNotIn(b"\x1b", saved)
            finally:
                harness.close()

    def test_whatsapp_external_link_number_found(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = self.run_handler(
                tmp, ["target.user", "txt"],
                fake_profile(
                    "Bookings open",
                    external_url="https://wa.me/8801712345678",
                ),
            )
            try:
                saved = (
                    Path(tmp) / "output" / "target.user"
                    / "public_contacts.txt"
                ).read_text(encoding="utf-8")
                self.assertIn("+8801712345678", saved)
                self.assertIn("source: external link", saved)
            finally:
                harness.close()


if __name__ == "__main__":
    unittest.main()
