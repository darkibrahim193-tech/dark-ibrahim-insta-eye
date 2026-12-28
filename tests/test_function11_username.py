# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Function 11 (Username Intelligence) tests.

Local inputs and dataset files only: no network, and no Instagram
availability checking. Covers format validation (plain, @name and
profile URL), the optional similarity threshold (blank = default
0.50, custom value filters, invalid entries reprompt with
[IE-1003]), dataset row accounting before results, coded handling
of blank/missing/malformed/symlinked datasets, and the comparison
verdicts with the anti-identity note.
"""

import io
import math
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
from insta_eye.username_intel import (  # noqa: E402
    DEFAULT_MIN_SIMILARITY,
    normalize_threshold,
    similar_from_file,
    similar_usernames,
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


def run_module(tmp, answers, width=100):
    harness = Harness(tmp, answers=answers, width=width)
    try:
        harness.app.username_intelligence()
        return harness.output()
    finally:
        harness.close()


DATASET = (
    "dark.ibrahim\n"
    "dark_ibrahim\n"
    "darkibrahim2\n"
    "alice\n"
    "dark.ibrahim\n"
    "bad!name\n"
    "\n"
)


class ValidateTests(unittest.TestCase):
    def test_validate_plain_at_and_url(self):
        with tempfile.TemporaryDirectory() as tmp:
            for raw in (
                "dark.ibrahim",
                "@dark.ibrahim",
                "https://www.instagram.com/dark.ibrahim/",
            ):
                output = run_module(tmp, ["1", raw])
                self.assertIn(
                    "@dark.ibrahim is a valid Instagram username format",
                    output,
                )
                self.assertIn("not checked", output)

    def test_validate_invalid_blank_and_foreign_url_coded(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = run_module(tmp, ["1", "bad!name"])
            self.assertIn("[IE-1001] Invalid", output)
            output = run_module(tmp, ["1", ""])
            self.assertIn("[IE-1001] Invalid: username is empty", output)
            output = run_module(tmp, ["1", "https://example.com/foo"])
            self.assertIn("[IE-1002] Invalid", output)

    def test_blank_choice_cancels(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = run_module(tmp, [""])
            self.assertIn("No choice entered", output)


class SimilarTests(unittest.TestCase):
    def _dataset(self, tmp, text=DATASET, name="dataset.txt"):
        path = Path(tmp) / name
        path.write_text(text, encoding="utf-8")
        return path

    def test_similar_default_threshold_and_accounting(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._dataset(tmp)
            output = run_module(
                tmp, ["2", "darkibrahim", str(path), ""]
            )
            self.assertIn("Dataset preview", output)
            self.assertIn("Dataset rows TXT, 6", output)
            self.assertIn("Dataset unique 4", output)
            self.assertIn("Dataset duplicates 1", output)
            self.assertIn("Dataset invalid 1", output)
            self.assertIn("Minimum similarity 0.50", output)
            self.assertIn("dark.ibrahim similarity 0.9565", output)
            self.assertIn("does not prove the accounts belong", output)
            self.assertNotIn("alice similarity", output)

    def test_custom_threshold_filters_results(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._dataset(tmp)
            output = run_module(
                tmp, ["2", "darkibrahim", str(path), "0.96"]
            )
            self.assertIn("No similar usernames found", output)
            self.assertIn("similarity 0.96 or above", output)
            output = run_module(
                tmp, ["2", "darkibrahim", str(path), "0.95"]
            )
            self.assertIn("Minimum similarity 0.95", output)
            self.assertIn("3 match(es)", output)

    def test_invalid_threshold_reprompts_with_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._dataset(tmp)
            output = run_module(
                tmp,
                ["2", "darkibrahim", str(path), "abc", "2", "nan",
                 "0.80"],
            )
            self.assertEqual(output.count("[IE-1003]"), 3)
            self.assertIn("Minimum similarity 0.80", output)
            self.assertIn("dark.ibrahim similarity", output)

    def test_blank_dataset_path_coded(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = run_module(tmp, ["2", "darkibrahim", ""])
            self.assertIn("[IE-1003] A dataset file path is needed",
                          output)

    def test_missing_malformed_and_symlink_dataset_coded(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "missing.txt"
            output = run_module(
                tmp, ["2", "darkibrahim", str(missing)]
            )
            self.assertIn("[IE-1003] Could not read dataset", output)

            bad = self._dataset(tmp, "{not json", "dataset.json")
            output = run_module(tmp, ["2", "darkibrahim", str(bad)])
            self.assertIn("[IE-1003] Could not read dataset", output)

            real = self._dataset(tmp)
            link = Path(tmp) / "link.txt"
            try:
                link.symlink_to(real)
            except OSError:
                self.skipTest("symlinks unavailable")
            output = run_module(tmp, ["2", "darkibrahim", str(link)])
            self.assertIn("[IE-1003] Could not read dataset", output)
            self.assertIn("symlink", output)

    def test_blank_target_cancels_before_dataset(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = run_module(tmp, ["2", ""])
            self.assertIn("No username entered", output)
            self.assertNotIn("Dataset", output)


class CompareTests(unittest.TestCase):
    def test_compare_verdicts_and_note(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = run_module(
                tmp, ["3", "dark.ibrahim", "@dark_ibrahim"]
            )
            self.assertIn("Username comparison", output)
            self.assertIn("Similarity 0.9167", output)
            self.assertIn("Edit distance 1", output)
            self.assertIn("Common prefix dark", output)
            self.assertIn("does not prove the accounts belong", output)
            self.assertIn("taken or available", output)

    def test_compare_blank_cancels(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = run_module(tmp, ["3", ""])
            self.assertIn("No username entered", output)
            self.assertNotIn("Username comparison", output)


class ThresholdUnitTests(unittest.TestCase):
    def test_normalize_threshold(self):
        self.assertEqual(DEFAULT_MIN_SIMILARITY, 0.5)
        self.assertEqual(normalize_threshold(0.8), 0.8)
        self.assertEqual(normalize_threshold("0.8"), 0.8)
        self.assertEqual(normalize_threshold(2), 1.0)
        self.assertEqual(normalize_threshold(-1), 0.0)
        self.assertEqual(normalize_threshold(math.inf), 1.0)
        self.assertEqual(normalize_threshold(math.nan), 0.5)
        self.assertEqual(normalize_threshold("abc"), 0.5)
        self.assertEqual(normalize_threshold(None), 0.5)

    def test_similar_usernames_threshold_and_sorting(self):
        dataset = ["dark_ibrahim", "dark.ibrahim", "alice"]
        matches = similar_usernames(
            "darkibrahim", dataset, limit=20, min_similarity=0.95
        )
        self.assertEqual(
            [m["username"] for m in matches],
            ["dark.ibrahim", "dark_ibrahim"],
        )
        self.assertEqual(
            similar_usernames(
                "darkibrahim", dataset, min_similarity=0.99
            ),
            [],
        )

    def test_similar_from_file_threshold(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "dataset.txt"
            path.write_text(DATASET, encoding="utf-8")
            self.assertEqual(
                len(similar_from_file("darkibrahim", path, limit=20)),
                3,
            )
            self.assertEqual(
                similar_from_file(
                    "darkibrahim", path, limit=20, min_similarity=0.99
                ),
                [],
            )


if __name__ == "__main__":
    unittest.main()
