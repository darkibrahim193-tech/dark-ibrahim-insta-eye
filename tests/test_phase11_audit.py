# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Phase 11 independent-audit regression tests.

Guards the packaging defect found by the audit (tool caches shipped in
the release-candidate ZIP) and re-probes secret redaction.
"""

import unittest
from pathlib import Path

from insta_eye.errors import redact_text

ROOT = Path(__file__).resolve().parent.parent


class PackagingHygieneTests(unittest.TestCase):
    def test_gitignore_covers_caches_sessions_and_private_reports(self):
        gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
        for pattern in (
            ".mypy_cache/",
            ".ruff_cache/",
            "__pycache__/",
            "session-*",
            "private-reports/",
            ".venv/",
        ):
            self.assertIn(pattern, gitignore)

    def test_no_private_reports_inside_package_tree(self):
        self.assertFalse((ROOT / "insta_eye" / "private-reports").exists())


class RedactionProbeTests(unittest.TestCase):
    def test_credential_shapes_are_redacted(self):
        sample = (
            "password=hunter2 token: abc123 "
            "Cookie: sessionid=xyz Authorization: Bearer qqq"
        )
        cleaned = redact_text(sample)
        for secret in ("hunter2", "abc123", "sessionid=xyz", "qqq"):
            self.assertNotIn(secret, cleaned)
        self.assertIn("[redacted]", cleaned)


if __name__ == "__main__":
    unittest.main()
