# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Username validation and path confinement tests."""

import tempfile
import unittest
from pathlib import Path

from insta_eye.validation import (
    confined_path,
    is_valid_username,
    parse_int,
    user_output_dir,
    validate_username,
)


class UsernameValidationTests(unittest.TestCase):
    def test_valid_usernames(self):
        for name in ("instagram", "dark.ibrahim", "user_123", "a", "A.B_c9"):
            self.assertTrue(is_valid_username(name), name)

    def test_at_prefix_is_normalized(self):
        valid, name, reasons = validate_username("@dark.ibrahim")
        self.assertTrue(valid)
        self.assertEqual(name, "dark.ibrahim")
        self.assertEqual(reasons, [])

    def test_invalid_usernames(self):
        for name in ("", " ", ".abc", "abc.", "a..b", "a" * 31,
                     "user name", "user-name", "user@name", "üser"):
            self.assertFalse(is_valid_username(name), name)

    def test_traversal_usernames_rejected(self):
        for name in ("../etc", "..\\windows", "/tmp/x", "a/b", "..", "."):
            self.assertFalse(is_valid_username(name), name)

    def test_reasons_are_reported(self):
        valid, _, reasons = validate_username(".a..b.")
        self.assertFalse(valid)
        self.assertGreaterEqual(len(reasons), 3)


class PathConfinementTests(unittest.TestCase):
    def test_confined_path_inside_base(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = confined_path(Path(tmp), "user", "reports")
            self.assertTrue(str(path).startswith(str(Path(tmp).resolve())))

    def test_confined_path_escape_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                confined_path(Path(tmp), "..", "outside")
            with self.assertRaises(ValueError):
                confined_path(Path(tmp), "/etc/passwd")

    def test_user_output_dir_created_and_confined(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = user_output_dir(Path(tmp), "Dark.Ibrahim")
            self.assertTrue(folder.is_dir())
            self.assertEqual(folder.name, "dark.ibrahim")
            with self.assertRaises(ValueError):
                user_output_dir(Path(tmp), "../evil")


class ParseIntTests(unittest.TestCase):
    def test_parse_and_clamp(self):
        self.assertEqual(parse_int("7", 5, 1, 50), 7)
        self.assertEqual(parse_int("", 5, 1, 50), 5)
        self.assertEqual(parse_int("abc", 5, 1, 50), 5)
        self.assertEqual(parse_int("999", 5, 1, 50), 50)
        self.assertEqual(parse_int("-3", 5, 1, 50), 1)


if __name__ == "__main__":
    unittest.main()
