# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Function 12 (Public Information Analysis) tests.

Mocked profiles and pasted text only: no live Instagram, and
links are categorized from the text, never visited. Covers the
module role guide (5 contacts+links, 8 profile
analyze/compare/snapshots, 12 full public-text analysis), the
public-profile path with metadata completeness and partial
labelling for restricted fields, and the pasted-text path with
an honest ``pasted public text`` source/target in the report
envelope, input line/character accounting, truncation labelling,
coded empty/invalid input, and terminal-escape neutralization.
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
from insta_eye.extract import analyze_bio  # noqa: E402
from insta_eye.reports import (  # noqa: E402
    generate_report,
    report_inventory,
    report_owner_label,
)

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


class Harness:
    def __init__(self, tmp, answers=(), width=100, profile=None):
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
        if profile is not None:
            self.app.get_profile = lambda username: profile

    def _input(self, prompt=""):
        return self.answers.pop(0) if self.answers else ""

    def raw(self):
        return self.buf.getvalue()

    def output(self):
        text = ANSI_RE.sub("", self.buf.getvalue())
        text = re.sub(r"[|│┃┏┓┗┛┡┩┳┻━─]", " ", text)
        return " ".join(text.split())

    def close(self):
        ui.console = self.old_console


def run_module(tmp, answers, profile=None, width=100):
    harness = Harness(tmp, answers=answers, width=width, profile=profile)
    try:
        harness.app.public_info_analysis()
        return harness
    finally:
        harness.close()


def report_files(tmp):
    return sorted((Path(tmp) / "output").rglob("*.*"))


def json_report(tmp):
    files = [p for p in report_files(tmp) if p.suffix == ".json"]
    assert len(files) == 1, files
    return files[0], json.loads(files[0].read_text(encoding="utf-8"))


PROFILE = {
    "username": "target.user",
    "full_name": "Target User",
    "userid": 12345,
    "biography": (
        "Cyber security lab. Mail hello@example.com "
        "https://example.com/about #security @dark.ibrahim"
    ),
    "external_url": "https://example.org/home",
    "followers": 100,
    "following": 10,
    "posts": 5,
    "is_private": False,
    "is_verified": False,
    "is_business_account": True,
    "profile_pic_url": "https://cdn.example.com/pic.jpg",
}


class RoleGuideTests(unittest.TestCase):
    def test_menu_guide_and_module_intro_distinguish_roles(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(tmp, answers=[""])
            try:
                ui.show_menu()
                harness.app.public_info_analysis()
                output = harness.output()
            finally:
                harness.close()
        self.assertIn("Module guide:", output)
        self.assertIn(
            "[5] publicly listed contacts + links from a profile",
            output,
        )
        self.assertIn(
            "[8] profile analyze / compare / snapshots", output
        )
        self.assertIn(
            "[12] full public-text analysis (profile or pasted text)",
            output,
        )
        self.assertIn("full public-text analysis", output)
        self.assertIn("Links are categorized, never visited", output)
        # Menu numbers: tools 1-13 unchanged, About added at 14.
        numbers = [number for number, _, _ in ui.MENU]
        self.assertEqual(
            numbers,
            ["1", "2", "3", "4", "5", "6", "7", "8", "9", "10",
             "11", "12", "13", "14", "99"],
        )

    def test_docs_distinguish_roles(self):
        usage = (ROOT / "USAGE.md").read_text(encoding="utf-8")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for text in (usage, readme):
            self.assertIn("full public-text analysis", text)
            self.assertIn("pasted public text", text)
        self.assertIn("[5] Public Contact Analyzer", usage)
        self.assertIn("[8] Advanced Profile Intelligence", usage)
        self.assertIn("[12] Public Information Analysis", usage)


class ProfilePathTests(unittest.TestCase):
    def test_profile_happy_completeness_and_envelope(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = run_module(
                tmp, ["1", "target.user"], profile=dict(PROFILE)
            )
            output = harness.output()
            path, payload = json_report(tmp)
        self.assertIn("Source public profile @target.user", output)
        self.assertIn("Status complete", output)
        self.assertIn("Metadata completeness 100.0% available", output)
        self.assertIn("(12/12 fields", output)
        self.assertIn("hello@example.com", output)
        self.assertIn("Link category:", output)
        self.assertIn("example.com", output)
        self.assertIn("Hashtags security", output)
        self.assertIn("Mentions dark.ibrahim", output)
        self.assertIn("target.user", str(path))
        self.assertEqual(payload["target"], "@target.user")
        self.assertEqual(payload["source"], "public profile")
        self.assertEqual(payload["unavailable"], {})
        observations = payload["observations"]
        self.assertFalse(observations["partial"])
        self.assertEqual(
            observations["metadata_completeness"]["total_fields"], 12
        )
        self.assertEqual(
            observations["profile"]["username"], "target.user"
        )

    def test_restricted_profile_partial_labelling(self):
        profile = dict(PROFILE)
        profile["external_url"] = ""
        profile["unavailable_fields"] = {
            "external_url": "login_required",
        }
        with tempfile.TemporaryDirectory() as tmp:
            harness = run_module(
                tmp, ["1", "target.user"], profile=profile
            )
            output = harness.output()
            _path, payload = json_report(tmp)
        self.assertIn("PARTIAL", output)
        self.assertIn("restricted", output)
        self.assertEqual(
            payload["unavailable"],
            {"external_url": "login_required"},
        )
        self.assertTrue(payload["observations"]["partial"])
        self.assertTrue(
            any("Partial analysis" in w for w in payload["warnings"])
        )
        completeness = payload["observations"]["metadata_completeness"]
        self.assertEqual(completeness["restricted"], 1)

    def test_invalid_choice_and_username_coded(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = run_module(tmp, ["9", ""])
            self.assertIn("[IE-1003] Invalid choice", harness.output())
            harness = run_module(tmp, ["1", "bad!name", ""])
            self.assertIn("[IE-1001] Invalid username", harness.output())
            self.assertEqual(report_files(tmp), [])


class PastedTextTests(unittest.TestCase):
    def test_pasted_happy_envelope_and_accounting(self):
        answers = [
            "2",
            "Reach us at team@example.net or +880 1712-345678",
            "Site https://example.com/team #osint @dark.ibrahim",
            "",
        ]
        with tempfile.TemporaryDirectory() as tmp:
            harness = run_module(tmp, answers)
            output = harness.output()
            path, payload = json_report(tmp)
            inventory = report_inventory(Path(tmp) / "output")
        self.assertIn("Source pasted public text", output)
        self.assertIn("Input lines 2", output)
        self.assertIn("team@example.net", output)
        self.assertIn("publicly listed in pasted public text", output)
        self.assertIn("Hashtags osint", output)
        self.assertIn("Mentions dark.ibrahim", output)
        # No username was asked for or invented.
        self.assertIn("pasted-text", str(path))
        self.assertEqual(payload["target"], "pasted public text")
        self.assertEqual(payload["source"], "pasted public text")
        self.assertNotIn("@", payload["target"])
        observations = payload["observations"]
        self.assertEqual(observations["input"]["lines"], 2)
        self.assertGreater(observations["input"]["characters"], 0)
        self.assertFalse(observations["input"]["truncated"])
        self.assertFalse(observations["partial"])
        self.assertEqual(
            observations["emails"][0]["source"], "pasted public text"
        )
        records = [
            r for r in inventory["records"]
            if r["report_type"] == "public-information"
        ]
        self.assertTrue(records)
        self.assertTrue(
            all(r["username"] == "pasted-text" for r in records)
        )
        self.assertEqual(report_owner_label("pasted-text"), "pasted-text")
        self.assertEqual(report_owner_label("target.user"), "@target.user")

    def test_empty_pasted_text_coded_no_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            harness = run_module(tmp, ["2", ""])
            output = harness.output()
            self.assertIn("[IE-1003] No public text was pasted", output)
            self.assertEqual(report_files(tmp), [])

    def test_oversized_pasted_text_truncated_and_labelled(self):
        big_line = "word " * 25_000  # 125,000 characters, one line
        with tempfile.TemporaryDirectory() as tmp:
            harness = run_module(tmp, ["2", big_line, ""])
            output = harness.output()
            _path, payload = json_report(tmp)
        self.assertIn("PARTIAL", output)
        self.assertIn("truncated", output)
        observations = payload["observations"]
        self.assertTrue(observations["input"]["truncated"])
        self.assertTrue(observations["partial"])
        self.assertLessEqual(
            observations["input"]["characters"], 100_000
        )
        self.assertTrue(
            any("truncated" in w for w in payload["warnings"])
        )

    def test_line_limit_truncated_and_labelled(self):
        answers = ["2"] + [f"line {i}" for i in range(501)] + [""]
        with tempfile.TemporaryDirectory() as tmp:
            harness = run_module(tmp, answers)
            output = harness.output()
            _path, payload = json_report(tmp)
        self.assertIn("Input lines 500", output)
        observations = payload["observations"]
        self.assertEqual(observations["input"]["lines"], 500)
        self.assertTrue(observations["input"]["truncated"])

    def test_terminal_escape_neutralized(self):
        answers = [
            "2",
            "\x1b[31mred\x1b[0m mail team@example.net "
            "\x1b]8;;https://evil.example\x07link\x1b]8;;\x07",
            "",
        ]
        with tempfile.TemporaryDirectory() as tmp:
            harness = run_module(tmp, answers)
            self.assertNotIn("\x1b", harness.raw())
            for path in report_files(tmp):
                self.assertNotIn(
                    b"\x1b", path.read_bytes(), str(path)
                )
            _path, payload = json_report(tmp)
        self.assertEqual(
            payload["observations"]["emails"][0]["value"],
            "team@example.net",
        )


class ReportEnvelopeUnitTests(unittest.TestCase):
    def test_folder_name_and_target_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = generate_report(
                Path(tmp), "", "public-information",
                {"word_count": 3}, formats=("json",),
                source="pasted public text",
                target="pasted public text",
                folder_name="pasted-text",
            )
            payload = json.loads(paths[0].read_text(encoding="utf-8"))
            self.assertIn("pasted-text", str(paths[0]))
            self.assertEqual(payload["target"], "pasted public text")
            self.assertEqual(payload["source"], "pasted public text")

    def test_invalid_folder_name_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            for bad in ("../escape", "Has Space", "-leading", ""):
                with self.assertRaises(ValueError):
                    generate_report(
                        Path(tmp), "", "public-information", {},
                        formats=("json",), folder_name=bad,
                    )

    def test_account_report_layout_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = generate_report(
                Path(tmp), "Target.User", "public-information",
                {"word_count": 1}, formats=("json",),
            )
            payload = json.loads(paths[0].read_text(encoding="utf-8"))
            self.assertIn("target.user", str(paths[0]))
            self.assertEqual(payload["target"], "@target.user")
            self.assertEqual(payload["source"], "public profile")

    def test_analyze_bio_source_label(self):
        result = analyze_bio(
            "mail team@example.net https://example.com",
            source="pasted public text",
        )
        self.assertEqual(result["emails"][0]["source"],
                         "pasted public text")
        self.assertIn(
            "publicly listed in pasted public text",
            result["emails"][0]["reason"],
        )
        sources = {
            source
            for link in result["link_intelligence"]["links"]
            for source in link["sources"]
        }
        self.assertEqual(sources, {"pasted public text"})
        # Default profile behaviour is unchanged.
        default = analyze_bio("mail team@example.net")
        self.assertEqual(default["emails"][0]["source"], "bio")


if __name__ == "__main__":
    unittest.main()
