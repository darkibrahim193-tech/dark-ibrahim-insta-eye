# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Phase 14 About & Developer tests (local, mocked browser)."""

import hashlib
import io
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from insta_eye import GITHUB_URL, TELEGRAM_HANDLE, ui  # noqa: E402
from insta_eye.about import (  # noqa: E402
    DEVELOPER_NAME,
    DEVELOPER_TITLE,
    INSTAGRAM_STATUS,
    LOGO_ASSET,
    PROFILE_LINKS,
    SLOGAN,
    TIKTOK_STATUS,
    ProfileLink,
    about_sections,
    open_profile_link,
    validate_profile_url,
)

EXPECTED_URLS = [
    "https://github.com/darkibrahim193-tech",
    "https://github.com/ibrahim-web-studio",
    "https://darkibrahim193-tech.github.io/",
    "https://ibrahim-web-studio.github.io/",
    "https://www.facebook.com/profile.php?id=61597188071401",
    "https://t.me/Hunter_1B4H14",
    "https://www.instagram.com/darkibrahim20/",
    "https://t.me/Darkhunterhex",
    "https://www.tiktok.com/@bughunter82",
    "https://t.me/DarkSovereign1",
]

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


def capture(width, fn, *args):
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
        fn(*args)
    finally:
        ui.console = old
    return ANSI_RE.sub("", buf.getvalue())


def make_app(answers):
    from insta_eye.app import InstaEyeApp
    from insta_eye.config import Config

    tmp = tempfile.mkdtemp()
    queue = iter(answers)
    return InstaEyeApp(
        config=Config(report_dir=tmp, session_dir=tmp),
        config_path=Path(tmp) / "config.json",
        input_fn=lambda prompt="": next(queue),
    )


class ProfileDataTests(unittest.TestCase):
    def test_identity_and_exact_verified_urls(self):
        self.assertEqual(DEVELOPER_NAME, "DARK IBRAHIM")
        self.assertEqual(
            DEVELOPER_TITLE,
            "Cyber Security Researcher & Tools Developer",
        )
        self.assertEqual(SLOGAN, "WE DEFEND, NOT DESTROY.")
        self.assertEqual(
            [link.url for link in PROFILE_LINKS], EXPECTED_URLS
        )
        labels = " ".join(link.label for link in PROFILE_LINKS)
        self.assertIn("personal profile", labels)
        self.assertIn("personal user account", labels)
        self.assertIn("Telegram Channel", labels)
        self.assertIn("Telegram Group", labels)
        self.assertEqual(GITHUB_URL, EXPECTED_URLS[0])
        self.assertEqual(TELEGRAM_HANDLE, "@Hunter_1B4H14")

    def test_owner_instagram_and_no_third_party_link(self):
        joined = " ".join(
            f"{link.label} {link.handle} {link.url}"
            for link in PROFILE_LINKS
        ).lower()
        self.assertIn("instagram.com/darkibrahim20", joined)
        self.assertNotIn("lqvp", joined)
        self.assertNotIn("termuxcommands", joined)
        self.assertIn("t.me/darksovereign1", joined)
        self.assertNotIn("ibrahimwebstudiobd", joined)
        self.assertIn("@darkibrahim20", INSTAGRAM_STATUS)
        self.assertIn("tiktok.com/@bughunter82", joined)
        self.assertIn("@bughunter82", TIKTOK_STATUS)
        tiktok = PROFILE_LINKS[-2]
        self.assertEqual(tiktok.group, "TikTok Profile")
        self.assertEqual(tiktok.handle, "@bughunter82")
        self.assertTrue(validate_profile_url(tiktok.url))
        group = PROFILE_LINKS[-1]
        self.assertEqual(group.group, "Telegram Channels & Group")
        self.assertEqual(group.handle, "@DarkSovereign1")
        self.assertIn("Telegram Group", group.label)
        personal = PROFILE_LINKS[5]
        self.assertIn("personal user account", personal.label)

    def test_url_validation_allowlist(self):
        for url in EXPECTED_URLS:
            self.assertTrue(validate_profile_url(url), url)
        for bad in (
            "http://github.com/darkibrahim193-tech",
            "https://evil.example/darkibrahim193-tech",
            "https://user:pass@github.com/x",
            "javascript:alert(1)",
            "https://t.me/Hunter_1B4H14#frag",
            "",
        ):
            self.assertFalse(validate_profile_url(bad), bad)

    def test_logo_asset_installed_as_supplied(self):
        asset = ROOT / LOGO_ASSET
        self.assertTrue(asset.is_file())
        digest = hashlib.sha256(asset.read_bytes()).hexdigest()
        self.assertEqual(
            digest,
            "54d7e9115768809051d89e7f8a34f486c733583b7ca182b"
            "88166201476577f27",
        )

    def test_sections_complete_and_honest(self):
        titles = [title for title, _lines in about_sections()]
        self.assertEqual(
            titles,
            [
                "Developer Profile", "About INSTA EYE",
                "Developer Information", "GitHub Accounts",
                "Official Websites", "Facebook Profile",
                "Personal Telegram", "Telegram Channels & Group",
                "Instagram Profiles", "TikTok Profile",
                "Technology Stack",
                "Security & Privacy", "Responsible OSINT",
                "Legal Disclaimer", "License & Credits",
            ],
        )
        text = "\n".join(
            line for _t, lines in about_sections() for line in lines
        )
        for url in EXPECTED_URLS:
            self.assertIn(url, text)
        self.assertIn("Personal user account - not a channel.", text)
        self.assertIn("Free Personal Use, Source-Available Proprietary", text)
        self.assertIn("Copyright (c) 2024-2026 DARK IBRAHIM", text)
        self.assertIn("instaloader", text)


class OpenLinkTests(unittest.TestCase):
    def test_open_uses_exact_url(self):
        seen = []
        link = PROFILE_LINKS[5]
        self.assertTrue(
            open_profile_link(link, opener=lambda u: seen.append(u) or True)
        )
        self.assertEqual(seen, ["https://t.me/Hunter_1B4H14"])

    def test_open_failure_never_raises(self):
        def boom(_url):
            raise RuntimeError("no browser")

        self.assertFalse(open_profile_link(PROFILE_LINKS[0], opener=boom))
        bad = ProfileLink("x", "x", "x", "https://evil.example/")
        self.assertFalse(
            open_profile_link(bad, opener=lambda u: True)
        )


class AboutScreenTests(unittest.TestCase):
    def test_menu_1_to_13_unchanged_plus_14(self):
        numbers = [number for number, _n, _c in ui.MENU]
        self.assertEqual(
            numbers, [str(n) for n in range(1, 15)] + ["99"]
        )
        app = make_app(["0"])
        self.assertEqual(
            sorted(app.modules, key=int),
            [str(n) for n in range(1, 15)],
        )

    def test_dispatch_about_and_back(self):
        app = make_app(["0"])
        out = capture(60, lambda: app.dispatch("14"))
        self.assertIn("DARK IBRAHIM", out)
        app = make_app([""])
        self.assertTrue(app.dispatch("about"))

    def test_sections_render_40_cols_no_overflow(self):
        for title, lines in about_sections():
            out = capture(40, ui.show_about_section, title, lines)
            for line in out.splitlines():
                self.assertLessEqual(len(line), 40, line)

    def test_open_link_flow_mocked_and_other_script_digit(self):
        # Bengali digit ৫ = About menu 5 (open), then ৬ = link 6,
        # then 0 = back.
        app = make_app(["৫", "৬", "0"])
        with mock.patch(
            "insta_eye.app.open_profile_link", return_value=True
        ) as opener:
            out = capture(60, app.about_developer)
        opener.assert_called_once()
        self.assertEqual(
            opener.call_args[0][0].url, "https://t.me/Hunter_1B4H14"
        )
        self.assertIn("Opening", out)

    def test_open_link_failure_shows_url(self):
        app = make_app(["5", "1", "0"])
        with mock.patch(
            "insta_eye.app.open_profile_link", return_value=False
        ):
            out = capture(80, app.about_developer)
        self.assertIn("Copy this URL", out)
        self.assertIn("github.com/darkibrahim193-tech", out)

    def test_invalid_choice_reprompts(self):
        app = make_app(["9", "0"])
        out = capture(60, app.about_developer)
        self.assertIn("Invalid choice", out)


if __name__ == "__main__":
    unittest.main()
