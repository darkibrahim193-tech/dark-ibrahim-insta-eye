# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Phase 6 UI/UX tests: dashboard, menu, states, responsive layout.

Rendering is captured through a redirected console at fixed widths;
no network, no real account. Works with rich and with the plain
fallback (whichever the running interpreter has).
"""

import io
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from insta_eye import ui  # noqa: E402

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


def capture(width, fn, *args, **kwargs):
    """Run a ui render function into a fixed-width capture console."""
    buf = io.StringIO()
    old = ui.console
    if ui.RICH_AVAILABLE:
        from rich.console import Console

        ui.console = Console(
            file=buf, width=width, no_color=True, legacy_windows=False
        )
    else:
        ui.console = ui.Console(file=buf, width=width)
    try:
        fn(*args, **kwargs)
    finally:
        ui.console = old
    return ANSI_RE.sub("", buf.getvalue())


class MenuStructureTests(unittest.TestCase):
    def test_numbers_unchanged_and_complete(self):
        numbers = [number for number, _, _ in ui.MENU]
        self.assertEqual(
            numbers,
            [str(n) for n in range(1, 15)] + ["99"],
        )

    def test_categories_contiguous_no_repeats(self):
        categories = [category for _, _, category in ui.MENU]
        seen = []
        for category in categories:
            if not seen or seen[-1] != category:
                self.assertNotIn(category, seen)
                seen.append(category)
        self.assertGreaterEqual(len(seen), 5)

    def test_dispatch_unchanged(self):
        from insta_eye.app import InstaEyeApp
        from insta_eye.config import Config

        app = InstaEyeApp(config=Config(), input_fn=lambda prompt="": "")
        self.assertEqual(
            sorted(app.modules, key=int), [str(n) for n in range(1, 15)]
        )

    def test_design_tokens_present(self):
        for token in ("border", "accent", "number", "text", "muted",
                      "success", "warning", "error"):
            self.assertIn(token, ui.TOKENS)
        self.assertEqual(ui.TOKENS["border"], "red")
        self.assertIn("yellow", ui.TOKENS["number"])
        self.assertIn("cyan", ui.TOKENS["accent"])


class ResponsiveRenderTests(unittest.TestCase):
    def assert_fits(self, text, width):
        for line in text.splitlines():
            self.assertLessEqual(len(line), width, line)

    def test_dashboard_and_menu_fit_widths(self):
        for width in (40, 60, 80, 120):
            banner = capture(width, ui.show_banner, None)
            menu = capture(width, ui.show_menu)
            self.assert_fits(banner, width)
            self.assert_fits(menu, width)

    def test_all_numbers_visible_at_40(self):
        menu = capture(40, ui.show_menu)
        for number in [str(n) for n in range(1, 15)] + ["99"]:
            self.assertRegex(menu, rf"(?m)(?:^|\s){number}(?:\s|\|)")
        for _, _, category in ui.MENU:
            self.assertIn(category, menu)

    def test_dashboard_real_status_no_fake_stats(self):
        banner = capture(80, ui.show_banner, "dark.ibrahim")
        self.assertIn("INSTA EYE", banner)
        self.assertIn("WE DEFEND, NOT DESTROY.", banner)
        self.assertIn("v5.1.0", banner)
        self.assertIn("Logged in as @dark.ibrahim", banner)
        self.assertIn("@Hunter_1B4H14", banner)
        self.assertIn("Dependencies", banner)
        logged_out = capture(80, ui.show_banner, None)
        self.assertIn("Not logged in", logged_out)

    def test_banner_is_dark_eye_with_developer_credit(self):
        # Owner-directed banner: big straight block DARK EYE in
        # red, exact grid (R leg/Y stem aligned), fits phones.
        self.assertEqual(ui.BANNER_TEXT, "DARK EYE")
        self.assertEqual(
            ui.BANNER_ART,
            "███   ██  ███  █  █    ████ █  █ ████\n"
            "█  █ █  █ █  █ █ █     █    █  █ █\n"
            "█  █ ████ ███  ██      ███   ██  ███\n"
            "█  █ █  █ █ █  █ █     █     ██  █\n"
            "███  █  █ █ █  █  █    ████  ██  ████",
        )
        self.assertLessEqual(
            max(len(line) for line in ui.BANNER_ART.splitlines()), 40
        )
        source = (ROOT / "insta_eye" / "ui.py").read_text(
            encoding="utf-8"
        )
        self.assertIn("[bold red]{escape(BANNER_ART)}", source)
        # Owner-directed eye: large, bold yellow and perfectly
        # left-right mirror-symmetric with a centred pupil.
        self.assertIn("[bold yellow]{escape(EYE_ART)}", source)
        eye_lines = ui.EYE_ART.splitlines()
        self.assertEqual(len(eye_lines), 9)
        self.assertLessEqual(max(len(line) for line in eye_lines), 40)
        mirror = str.maketrans(
            "<>()/\\╭╮╰╯╱╲", "><)(\\/╮╭╯╰╲╱"
        )
        for line in eye_lines:
            padded = line.ljust(39)
            self.assertEqual(padded, padded.translate(mirror)[::-1])
        self.assertEqual(eye_lines[4][19], "●")  # centred pupil
        for width in (40, 80):
            banner = capture(width, ui.show_banner, None)
            self.assert_fits(banner, width)
            self.assertIn("INSTA EYE", banner)
            self.assertIn("WE DEFEND, NOT DESTROY.", banner)
            self.assertIn("DARK IBRAHIM", banner)  # developer credit
            for line in ui.BANNER_ART.splitlines():
                self.assertIn(line, banner)
            for line in eye_lines:
                self.assertIn(line, banner)

    def test_result_table_wraps_and_keeps_availability(self):
        rows = [
            ("Username", "@example"),
            ("Bio", "a long public bio that must wrap on a narrow "
                    "phone terminal without overflowing the screen"),
            ("External URL",
             "Unavailable (login required - use option [7] first)"),
        ]
        text = capture(
            40, ui.show_key_values, "Profile @example", rows,
            subtitle="Source: public profile - collected 2026-12-27",
        )
        self.assert_fits(text, 40)
        flat = " ".join(re.sub(r"[|\u2502]", " ", text).split())
        self.assertIn("Unavailable (login required", flat)

    def test_untrusted_text_sanitized_in_results(self):
        rows = [("Bio", "\x1b[31mRED\x1b[0m \x1b]8;;http://evil\x07link")]
        text = capture(60, ui.show_key_values, "Profile", rows)
        self.assertNotIn("\x1b", text)
        self.assertIn("RED", text)


class StatusStateTests(unittest.TestCase):
    def test_every_state_has_icon_and_label(self):
        for state, (icon, label, _token) in ui.STATUS_STATES.items():
            text = capture(60, ui.status_line, state, "something happened")
            self.assertIn(icon, text, state)
            self.assertIn(label, text, state)
            self.assertIn("something happened", text, state)

    def test_empty_state_has_hint(self):
        text = capture(60, ui.empty_state, "No reports found.",
                       "Run module 1 first.")
        self.assertIn("NO RESULTS", text)
        self.assertIn("Run module 1 first.", text)

    def test_progress_measurable_only(self):
        known = capture(60, ui.progress_line, 51200, 102400)
        self.assertIn("50%", known)
        unknown = capture(60, ui.progress_line, 51200, None)
        self.assertNotIn("%", unknown)
        self.assertIn("50 KB", unknown)


class InputExperienceTests(unittest.TestCase):
    def test_username_hint_and_validation_feedback(self):
        answers = iter(["https://example.com/nope", "@dark.ibrahim"])
        prompts = []
        buf = io.StringIO()
        old = ui.console
        if ui.RICH_AVAILABLE:
            from rich.console import Console

            ui.console = Console(file=buf, width=60, no_color=True)
        else:
            ui.console = ui.Console(file=buf, width=60)
        try:
            name = ui.ask_username(
                lambda prompt="": prompts.append(prompt) or next(answers)
            )
        finally:
            ui.console = old
        self.assertEqual(name, "dark.ibrahim")
        shown = ANSI_RE.sub("", buf.getvalue())
        self.assertIn("Accepted:", shown)
        self.assertIn("blank cancels", shown)
        self.assertIn("ERROR", shown)

    def test_username_blank_cancels(self):
        text_holder = {}

        def run():
            text_holder["name"] = ui.ask_username(lambda prompt="": "")

        shown = capture(60, run)
        self.assertIsNone(text_holder["name"])
        self.assertIn("CANCELLED", shown)

    def test_choice_blank_cancels(self):
        holder = {}
        shown = capture(
            60,
            lambda: holder.update(
                choice=ui.ask_choice(["1", "2"], lambda prompt="": "")
            ),
        )
        self.assertIsNone(holder["choice"])
        self.assertIn("CANCELLED", shown)


class SettingsViewTests(unittest.TestCase):
    def test_settings_grouped_real_values_only(self):
        from insta_eye.config import Config

        values = Config().to_dict()
        text = capture(80, ui.show_settings, values)
        for group, fields in ui.SETTINGS_GROUPS:
            self.assertIn(group, text)
            for key, _explanation in fields:
                self.assertIn(key, values)
                self.assertIn(key, text)
        self.assertIn(str(values["download_timeout"]), text)


class SubprocessUiTests(unittest.TestCase):
    def run_tool(self, args, inp, env_extra=None):
        env = dict(os.environ)
        if env_extra:
            env.update(env_extra)
        return subprocess.run(
            [sys.executable, "main.py", *args],
            input=inp,
            capture_output=True,
            text=True,
            cwd=str(ROOT),
            env=env,
            timeout=30,
        )

    def test_no_color_env_produces_no_ansi(self):
        result = self.run_tool([], "99\n", {"NO_COLOR": "1", "COLUMNS": "60"})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("\x1b[", result.stdout)

    def test_narrow_menu_exit_clean(self):
        result = self.run_tool([], "99\n", {"COLUMNS": "40"})
        self.assertEqual(result.returncode, 0, result.stderr)
        for line in result.stdout.splitlines():
            self.assertLessEqual(len(ANSI_RE.sub("", line)), 40, line)
        self.assertIn("WE DEFEND, NOT DESTROY.", result.stdout)

    def test_help_and_version_unchanged(self):
        help_result = self.run_tool(["--help"], "")
        self.assertEqual(help_result.returncode, 0)
        self.assertIn("--diagnostics", help_result.stdout)
        version_result = self.run_tool(["--version"], "")
        self.assertIn("v5.1.0", version_result.stdout)


if __name__ == "__main__":
    unittest.main()
