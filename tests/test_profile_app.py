# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Profile analysis, image parsing and menu dispatch smoke tests."""

import struct
import tempfile
import unittest
import zlib
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

from insta_eye.app import InstaEyeApp
from insta_eye.config import Config
from insta_eye.profile import (
    analyze_profile,
    compare_profiles,
    download_image,
    fmt_num,
    image_dimensions,
    profile_to_dict,
)
from insta_eye.ui import MENU


def fake_profile(**overrides):
    data = dict(
        username="dark.ibrahim",
        full_name="DARK IBRAHIM",
        userid=12345,
        biography="Cyber Security Expert #BugHunter hello@example.com",
        external_url="https://example.com",
        followers=1000,
        followees=100,
        mediacount=25,
        is_private=False,
        is_verified=False,
        is_business_account=True,
        profile_pic_url="https://example.com/pic.jpg",
    )
    data.update(overrides)
    return SimpleNamespace(**data)


class ProfileTests(unittest.TestCase):
    def test_profile_to_dict_safe_fields(self):
        data = profile_to_dict(fake_profile(followers=None, mediacount=None))
        self.assertIsNone(data["followers"])
        self.assertEqual(fmt_num(data["followers"]), "N/A")
        self.assertEqual(fmt_num(1234567), "1,234,567")
        self.assertEqual(fmt_num(True), "N/A")

    def test_missing_attributes_do_not_crash(self):
        data = profile_to_dict(SimpleNamespace(username="someone"))
        self.assertEqual(data["username"], "someone")
        self.assertEqual(data["biography"], "")

    def test_analyze_profile(self):
        analysis = analyze_profile(fake_profile())
        self.assertEqual(analysis["account_type"], "public")
        self.assertEqual(analysis["follower_following_ratio"], 10.0)
        self.assertEqual(len(analysis["bio_analysis"]["emails"]), 1)

    def test_compare_profiles(self):
        result = compare_profiles(
            fake_profile(), fake_profile(username="other", followers=1500)
        )
        self.assertEqual(result["deltas_second_minus_first"]["followers"], 500)


def synthetic_png(width=320, height=240):
    def chunk(tag, data):
        raw = tag + data
        return (
            struct.pack(">I", len(data)) + raw
            + struct.pack(">I", zlib.crc32(raw) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
        + chunk(b"IEND", b"")
    )


def synthetic_jpeg(width=640, height=480):
    sof = (
        b"\xff\xc0" + struct.pack(">H", 17) + b"\x08"
        + struct.pack(">HH", height, width) + b"\x03\x01\x22\x00\x02\x11\x01\x03\x11\x01"
    )
    return b"\xff\xd8" + sof + b"\xff\xd9"


class ImageTests(unittest.TestCase):
    def test_png_and_jpeg_dimensions(self):
        self.assertEqual(
            image_dimensions(synthetic_png()),
            {"format": "png", "width": 320, "height": 240},
        )
        self.assertEqual(
            image_dimensions(synthetic_jpeg()),
            {"format": "jpeg", "width": 640, "height": 480},
        )
        self.assertEqual(image_dimensions(b"junk")["format"], "unknown")

    def test_download_image_streaming_and_metadata(self):
        response = MagicMock()
        response.headers = {"Content-Type": "image/png"}
        response.iter_content.return_value = [synthetic_png()]
        response.raise_for_status.return_value = None
        session = MagicMock()
        session.get.return_value = response
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "pic.png"
            meta = download_image("https://example.com/pic.png", dest, session=session)
            self.assertTrue(dest.is_file())
            self.assertEqual(meta["width"], 320)
            self.assertEqual(meta["content_type"], "image/png")

    def test_download_image_rejects_wrong_type_and_oversize(self):
        response = MagicMock()
        response.headers = {"Content-Type": "text/html"}
        response.raise_for_status.return_value = None
        session = MagicMock()
        session.get.return_value = response
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                download_image("https://example.com/x", Path(tmp) / "x", session=session)

        response.headers = {"Content-Type": "image/jpeg"}
        response.iter_content.return_value = [b"x" * 2048]
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                download_image(
                    "https://example.com/x.jpg", Path(tmp) / "x.jpg",
                    session=session, max_bytes=1024,
                )


class MenuDispatchTests(unittest.TestCase):
    def make_app(self, tmp):
        config = Config(report_dir=str(Path(tmp) / "output"),
                        session_dir=str(Path(tmp)))
        return InstaEyeApp(
            config=config,
            config_path=Path(tmp) / "config.json",
            input_fn=lambda prompt="": "",
        )

    def test_menu_numbers_and_labels(self):
        numbers = [number for number, _, _ in MENU]
        self.assertEqual(numbers[:7], ["1", "2", "3", "4", "5", "6", "7"])
        self.assertEqual(numbers[-1], "99")
        labels = " ".join(name for _, name, _ in MENU)
        self.assertNotIn("Anonymous", labels)

    def test_every_menu_option_has_handler(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = self.make_app(tmp)
            for number, _, _ in MENU:
                if number == "99":
                    continue
                self.assertIn(number, app.modules)

    def test_dispatch_exit_and_invalid(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = self.make_app(tmp)
            self.assertFalse(app.dispatch("99"))
            self.assertTrue(app.dispatch("42"))

    def test_dispatch_username_validation_module(self):
        answers = iter(["1", "dark.ibrahim"])
        with tempfile.TemporaryDirectory() as tmp:
            config = Config(report_dir=str(Path(tmp) / "output"),
                            session_dir=str(Path(tmp)))
            app = InstaEyeApp(
                config=config,
                config_path=Path(tmp) / "config.json",
                input_fn=lambda prompt="": next(answers),
            )
            self.assertTrue(app.dispatch("11"))


if __name__ == "__main__":
    unittest.main()
