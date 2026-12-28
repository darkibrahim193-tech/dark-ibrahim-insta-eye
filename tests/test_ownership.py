# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Ownership watermark, manifest and signature verification tests."""

import json
import tempfile
import unittest
from pathlib import Path

from insta_eye.about import about_sections
from insta_eye.ownership import (
    COPYRIGHT_NOTICE,
    MANIFEST_NAME,
    ed25519_verify,
    ownership_lines,
    project_root,
    verify_ownership,
    write_manifest,
)
from insta_eye.reports import (
    build_report_envelope,
    render_csv,
    render_html,
    render_json,
    render_txt,
)


class ManifestTests(unittest.TestCase):
    def test_repository_manifest_is_intact(self):
        status = verify_ownership(project_root())
        self.assertEqual(status.attribution, "ATTRIBUTION INTACT")
        self.assertGreater(status.checked, 50)
        self.assertEqual(status.mismatched, [])
        self.assertEqual(status.missing, [])

    def test_signature_not_verified_without_owner_signature(self):
        status = verify_ownership(project_root())
        self.assertEqual(status.signature, "RELEASE SIGNATURE NOT VERIFIED")

    def _tree(self, tmp):
        root = Path(tmp)
        (root / "insta_eye").mkdir()
        (root / "LICENSE").write_text("owner license\n", encoding="utf-8")
        (root / "insta_eye" / "tool.py").write_text(
            "# Copyright DARK IBRAHIM\n", encoding="utf-8"
        )
        write_manifest(root)
        return root

    def test_tampered_file_reports_modified_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self._tree(tmp)
            self.assertEqual(
                verify_ownership(root).attribution, "ATTRIBUTION INTACT"
            )
            (root / "insta_eye" / "tool.py").write_text(
                "# rebranded\n", encoding="utf-8"
            )
            status = verify_ownership(root)
            self.assertEqual(status.attribution, "MODIFIED COPY")
            self.assertIn("insta_eye/tool.py", status.mismatched)

    def test_missing_file_reports_modified_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self._tree(tmp)
            (root / "LICENSE").unlink()
            status = verify_ownership(root)
            self.assertEqual(status.attribution, "MODIFIED COPY")
            self.assertIn("LICENSE", status.missing)

    def test_missing_manifest_is_unverified(self):
        with tempfile.TemporaryDirectory() as tmp:
            status = verify_ownership(Path(tmp))
            self.assertEqual(status.attribution, "UNVERIFIED")
            self.assertEqual(
                status.signature, "RELEASE SIGNATURE NOT VERIFIED"
            )

    def test_manifest_records_owner_and_license(self):
        manifest = json.loads(
            (project_root() / MANIFEST_NAME).read_text(encoding="utf-8")
        )
        self.assertEqual(manifest["owner"], "DARK IBRAHIM")
        self.assertEqual(manifest["license_identifier"], "CUSTOM-PROPRIETARY")
        self.assertIn("LICENSE", manifest["files"])
        self.assertIn("insta_eye/ownership.py", manifest["files"])


class SignatureTests(unittest.TestCase):
    # RFC 8032 Ed25519 test vector 1 (empty message).
    PUBLIC_KEY = bytes.fromhex(
        "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a"
    )
    SIGNATURE = bytes.fromhex(
        "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e06522490155"
        "5fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b"
    )

    def test_rfc8032_vector_verifies(self):
        self.assertTrue(
            ed25519_verify(self.SIGNATURE, b"", self.PUBLIC_KEY)
        )

    def test_tampered_message_fails(self):
        self.assertFalse(
            ed25519_verify(self.SIGNATURE, b"tampered", self.PUBLIC_KEY)
        )

    def test_garbage_signature_fails(self):
        self.assertFalse(ed25519_verify(b"\x00" * 64, b"", self.PUBLIC_KEY))
        self.assertFalse(ed25519_verify(b"short", b"", self.PUBLIC_KEY))


class WatermarkTests(unittest.TestCase):
    DATA = {"username": "dark.ibrahim"}

    def test_envelope_carries_ownership(self):
        envelope = build_report_envelope("Profile", self.DATA)
        self.assertEqual(envelope["copyright"], COPYRIGHT_NOTICE)
        self.assertEqual(envelope["ownership"]["owner"], "DARK IBRAHIM")

    def test_every_report_format_carries_watermark(self):
        envelope = build_report_envelope("Profile", self.DATA)
        for rendered in (
            render_txt("Profile", self.DATA, envelope),
            render_json("Profile", self.DATA, envelope),
            render_csv("Profile", self.DATA, envelope),
            render_csv("Profile", self.DATA),
            render_html("Profile", self.DATA, envelope),
        ):
            self.assertIn(COPYRIGHT_NOTICE, rendered)

    def test_about_shows_live_ownership_status(self):
        lines = [
            line for _title, section in about_sections() for line in section
        ]
        self.assertIn(COPYRIGHT_NOTICE, lines)
        self.assertIn("Ownership: ATTRIBUTION INTACT", lines)
        self.assertIn("NOT VERIFIED", lines)

    def test_ownership_lines_are_phone_width(self):
        for line in ownership_lines(project_root()):
            self.assertLessEqual(len(line), 44)


if __name__ == "__main__":
    unittest.main()
