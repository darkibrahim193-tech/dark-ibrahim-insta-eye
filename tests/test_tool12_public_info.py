# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Tool 12 (Public Information Analysis) independent-audit tests.

Mocked/local text only: no live Instagram, links never visited.
"""

import io
import json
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
from insta_eye.extract import analyze_bio, extract_links  # noqa: E402

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


class Harness:
    def __init__(self, tmp, answers=(), profile=None):
        self.tmp = Path(tmp)
        self.answers = list(answers)
        self.buf = io.StringIO()
        self.old = ui.console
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
        self.app = InstaEyeApp(
            config=Config(
                report_dir=str(self.tmp / "output"),
                session_dir=str(self.tmp),
            ),
            config_path=self.tmp / "config.json",
            session=session,
            input_fn=lambda prompt="": (
                self.answers.pop(0) if self.answers else ""
            ),
        )
        if profile is not None:
            self.app.get_profile = lambda username: profile

    def output(self):
        text = ANSI_RE.sub("", self.buf.getvalue())
        text = re.sub(r"[|│┃┏┓┗┛┡┩┳┻━─]", " ", text)
        return " ".join(text.split())

    def close(self):
        ui.console = self.old


def run(tmp, answers, profile=None):
    harness = Harness(tmp, answers, profile)
    try:
        harness.app.public_info_analysis()
        return harness
    finally:
        harness.close()


class LinkTests(unittest.TestCase):
    def test_www_link_not_truncated(self):
        links = extract_links("see www.example.org/page now")
        self.assertEqual(links[0]["url"], "www.example.org/page")
        self.assertEqual(links[0]["domain"], "example.org")
        result = analyze_bio("www.example.com/page")
        self.assertEqual(
            result["link_intelligence"]["links"][0]["normalized"],
            "https://example.com/page",
        )

    def test_ipv6_link_no_crash(self):
        result = analyze_bio("https://[2001:db8::1]/x https://[::1")
        self.assertEqual(result["links"][0]["domain"], "2001:db8::1")
        self.assertGreaterEqual(
            result["link_intelligence"]["malformed_count"], 0
        )

    def test_credential_link_secret_never_reported(self):
        result = analyze_bio(
            "https://user:secretpass@example.com/ "
            "https://example.com:99999/"
        )
        blob = json.dumps(result)
        self.assertNotIn("secretpass", blob)
        self.assertEqual(result["emails"], [])
        malformed = result["link_intelligence"]["malformed"]
        self.assertEqual(len(malformed), 2)
        self.assertIn("***@", malformed[0]["original"])

    def test_external_whatsapp_contact_and_malformed(self):
        result = analyze_bio("bio", "https://wa.me/8801712345678")
        self.assertEqual(
            result["phones"][0]["value"], "+8801712345678"
        )
        self.assertEqual(result["phones"][0]["source"], "external link")
        bad = analyze_bio("bio", "javascript:alert(1)")
        malformed = bad["link_intelligence"]["malformed"]
        self.assertEqual(malformed[0]["source"], "external link")
        self.assertIn("unsupported scheme", malformed[0]["reason"])


class TagMentionTests(unittest.TestCase):
    def test_unicode_hashtags_whole(self):
        result = analyze_bio("#বাংলা #ঢাকা_শহর #café #CAFÉ")
        self.assertIn("বাংলা", result["hashtags"])
        self.assertIn("ঢাকা_শহর", result["hashtags"])
        self.assertEqual(result["hashtags"].count("café"), 1)

    def test_url_fragment_and_path_not_tag_or_mention(self):
        result = analyze_bio(
            "https://example.com/@user#section #real @real.user"
        )
        self.assertEqual(result["hashtags"], ["real"])
        self.assertEqual(result["mentions"], ["real.user"])

    def test_invalid_mentions_not_truncated_or_invented(self):
        result = analyze_bio(
            "@.alice @alice..bob @alice. @" + "a" * 35 + " @@bob"
        )
        self.assertEqual(result["mentions"], ["alice"])


class BoundTests(unittest.TestCase):
    def test_caps_state_exact_totals(self):
        result = analyze_bio(
            " ".join(f"#tag{i}" for i in range(250))
            + " "
            + " ".join(f"@user{i}" for i in range(250))
        )
        self.assertEqual(result["counts"]["hashtags"], 250)
        self.assertEqual(result["counts"]["mentions"], 250)
        self.assertTrue(result["truncated"]["hashtags"])
        self.assertEqual(len(result["hashtags"]), 200)

    def test_link_cap_total_and_intelligence_agree(self):
        result = analyze_bio(
            " ".join(f"https://example{i}.com/" for i in range(250))
        )
        self.assertEqual(result["counts"]["links"], 250)
        self.assertTrue(result["truncated"]["links"])
        self.assertEqual(result["link_intelligence"]["total"], 250)
        self.assertEqual(result["link_intelligence"]["unique"], 250)

    def test_long_text_partial_token_not_reported(self):
        text = "word " * 19990 + "+8801712345678"
        result = analyze_bio(text + " padding" * 100)
        self.assertTrue(result["text_truncated"])
        self.assertEqual(result["input_length"], len(text) + 800)
        for phone in result["phones"]:
            self.assertNotEqual(phone["value"], "+880171234567")


class ModuleTests(unittest.TestCase):
    def test_pasted_cut_contact_not_fabricated(self):
        line = "a " * 49995 + "+8801712345678"
        with tempfile.TemporaryDirectory() as tmp:
            harness = run(tmp, ["2", line, ""])
            output = harness.output()
            files = list((Path(tmp) / "output").rglob("*.json"))
            payload = json.loads(files[0].read_text(encoding="utf-8"))
        self.assertIn("PARTIAL", output)
        phones = payload["observations"]["phones"]
        self.assertNotIn(
            "+880171234567", [p["value"] for p in phones]
        )

    def test_screen_counts_and_malformed_detail(self):
        profile = {
            "username": "target.user",
            "full_name": "Target",
            "userid": 1,
            "biography": "www.example.com/page #বাংলা @dark.ibrahim",
            "external_url": "javascript:alert(1)",
            "followers": 10,
            "following": 1,
            "posts": 1,
            "is_private": False,
            "is_verified": False,
            "is_business_account": False,
            "profile_pic_url": "",
        }
        with tempfile.TemporaryDirectory() as tmp:
            harness = run(tmp, ["1", "target.user"], profile)
            output = harness.output()
        self.assertIn("Unique links 1", output)
        self.assertIn("Malformed links 1", output)
        self.assertIn("unsupported scheme", output)
        self.assertIn("Hashtag count 1", output)


if __name__ == "__main__":
    unittest.main()
