# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Phase 7 targeted tests: link intelligence, comparison, reports,
local search/filter, change tracking and explainable analysis.

All fixtures are synthetic/local; no live Instagram access.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from insta_eye.analysis import (
    SIMILARITY_NOTE,
    analyze_links,
    categorize_domain,
    compare_text,
    consistency_warnings,
    metadata_completeness,
    normalize_url,
)
from insta_eye.extract import analyze_bio
from insta_eye.profile import analyze_profile, compare_profiles, profile_fields
from insta_eye.reports import (
    build_report_envelope,
    filter_reports,
    generate_report,
    render_csv,
    render_json,
    render_txt,
    report_records,
)
from insta_eye.snapshots import (
    classify_snapshot_diff,
    clear_snapshots,
    latest_diff,
    list_snapshots,
    save_snapshot,
)

PROFILE = {
    "username": "alice.example",
    "full_name": "Alice Example",
    "userid": 42,
    "biography": "Photographer https://www.youtube.com/@alice",
    "external_url": "https://linktr.ee/alice",
    "followers": 1000,
    "following": 100,
    "posts": 25,
    "is_private": False,
    "is_verified": False,
    "is_business_account": True,
    "profile_pic_url": "https://cdn.example.com/pic.jpg",
    "unavailable_fields": {},
}


class LinkIntelligenceTests(unittest.TestCase):
    def test_normalize_url_rules(self):
        info = normalize_url(
            "HTTPS://www.YouTube.com/@alice/?utm_source=ig&b=2&a=1#frag"
        )
        self.assertTrue(info["valid"])
        self.assertEqual(
            info["normalized"], "https://youtube.com/@alice?a=1&b=2"
        )
        self.assertEqual(info["domain"], "youtube.com")

    def test_normalize_url_rejects_malformed(self):
        for raw in ("", "not a url", "ftp://example.com/x",
                    "https://user:pass@example.com/",
                    "https://exa mple.com/", 42, None):
            self.assertFalse(normalize_url(raw)["valid"], raw)

    def test_categorize_domain_rules(self):
        self.assertEqual(categorize_domain("m.youtube.com")[0], "video")
        self.assertEqual(categorize_domain("t.me")[0], "messaging")
        self.assertEqual(categorize_domain("bit.ly")[0], "shortener")
        self.assertEqual(categorize_domain("instagram.com")[0], "social")
        self.assertEqual(categorize_domain("example.org")[0], "other")

    def test_analyze_links_duplicates_and_malformed(self):
        summary = analyze_links([
            {"url": "https://www.youtube.com/@alice?utm_source=x",
             "source": "bio"},
            {"url": "youtube.com/@alice/", "source": "caption"},
            {"url": "https://t.me/alice", "source": "bio"},
            {"url": "not a url", "source": "bio"},
        ])
        self.assertEqual(summary["total"], 4)
        self.assertEqual(summary["unique"], 2)
        self.assertEqual(summary["duplicate_count"], 1)
        self.assertEqual(summary["malformed_count"], 1)
        self.assertEqual(summary["by_category"], {"messaging": 1, "video": 1})
        duplicate = summary["duplicates"][0]
        self.assertEqual(duplicate["sources"], ["bio", "caption"])
        self.assertIn("never visited", summary["note"])

    def test_analyze_links_bounded(self):
        summary = analyze_links(
            [f"https://example{i}.com/" for i in range(2000)]
        )
        self.assertLessEqual(summary["total"], 500)

    def test_analyze_bio_link_intelligence_sources(self):
        result = analyze_bio(
            "see https://youtu.be/abc", "https://youtu.be/abc"
        )
        summary = result["link_intelligence"]
        self.assertEqual(summary["unique"], 1)
        self.assertEqual(summary["duplicate_count"], 1)
        self.assertEqual(
            summary["links"][0]["sources"], ["bio", "external link"]
        )


class ComparisonTests(unittest.TestCase):
    def test_compare_text_exact_similar_different_missing(self):
        self.assertEqual(
            compare_text("Alice  Example", "alice example")["status"],
            "exact",
        )
        similar = compare_text(
            "Cyber security expert and bug hunter",
            "Cyber security expert and bug hunters",
        )
        self.assertEqual(similar["status"], "similar")
        self.assertGreaterEqual(similar["similarity"], 0.85)
        self.assertEqual(
            compare_text("photographer", "accountant")["status"],
            "different",
        )
        missing = compare_text("", "anything")
        self.assertEqual(missing["status"], "missing")
        self.assertIsNone(missing["similarity"])

    def test_compare_profiles_detailed_and_privacy_note(self):
        other = dict(
            PROFILE,
            username="alice.example2",
            biography="Photographer https://www.youtube.com/@alice!",
            followers=1500,
            unavailable_fields={"external_url": "login_required"},
            external_url="",
        )
        result = compare_profiles(
            PROFILE, other,
            first_collected_at="2026-12-01T00:00:00Z",
            second_collected_at="2026-12-27T00:00:00Z",
        )
        # Backward-compatible keys unchanged.
        self.assertEqual(result["deltas_second_minus_first"]["followers"], 500)
        self.assertIn("comparison", result)
        self.assertEqual(
            result["text_comparison"]["full_name"]["status"], "exact"
        )
        self.assertEqual(
            result["text_comparison"]["external_url"]["status"], "missing"
        )
        self.assertEqual(
            result["availability"]["external_url"]["second"], "restricted"
        )
        self.assertEqual(
            result["collected_at"]["second"], "2026-12-27T00:00:00Z"
        )
        self.assertEqual(result["similarity_note"], SIMILARITY_NOTE)
        self.assertIn("does not prove", result["similarity_note"])


class CompletenessAndConsistencyTests(unittest.TestCase):
    def test_metadata_completeness_counts(self):
        profile = dict(
            PROFILE, biography="",
            unavailable_fields={"external_url": "login_required",
                                "userid": "unavailable"},
        )
        summary = metadata_completeness(profile_fields(profile))
        self.assertEqual(summary["total_fields"], 12)
        self.assertEqual(summary["restricted"], 1)
        self.assertEqual(summary["unavailable"], 1)
        self.assertGreaterEqual(summary["empty"], 1)
        self.assertLess(summary["percent_available"], 100.0)

    def test_consistency_warnings_are_observations(self):
        warnings = consistency_warnings(
            dict(PROFILE, followers=100000, following=10)
        )
        codes = {warning["code"] for warning in warnings}
        self.assertIn("ratio_high", codes)
        for warning in warnings:
            self.assertIn("observation", warning["rule"])

    def test_analyze_profile_includes_phase7_summaries(self):
        analysis = analyze_profile(dict(PROFILE))
        self.assertIn("metadata_completeness", analysis)
        self.assertIn("consistency_warnings", analysis)
        self.assertEqual(
            analysis["bio_analysis"]["link_intelligence"]["unique"], 2
        )


class StructuredReportTests(unittest.TestCase):
    DATA = {
        "profile": {"username": "alice", "biography": "ঢাকা photographer"},
        "unavailable_fields": {"external_url": "login_required"},
        "note": "=formula-injection",
    }

    def test_envelope_schema(self):
        envelope = build_report_envelope(
            "profile-intelligence", self.DATA, target="@alice",
            source="public profile", warnings=["one field restricted"],
        )
        self.assertEqual(envelope["schema_version"], 1)
        self.assertEqual(envelope["target"], "@alice")
        self.assertEqual(
            envelope["unavailable"], {"external_url": "login_required"}
        )
        self.assertEqual(envelope["conclusions"], [])
        self.assertEqual(envelope["observations"], envelope["data"])

    def test_renderers_carry_envelope_and_unicode(self):
        envelope = build_report_envelope(
            "t", self.DATA, target="@alice", warnings=["careful"]
        )
        payload = json.loads(render_json("t", self.DATA, envelope))
        self.assertEqual(payload["target"], "@alice")
        self.assertIn("ঢাকা", render_json("t", self.DATA, envelope))
        txt = render_txt("t", self.DATA, envelope)
        self.assertIn("Target: @alice", txt)
        self.assertIn("Unavailable: external_url", txt)
        self.assertIn("Observations:", txt)
        csv_text = render_csv("t", self.DATA, envelope)
        self.assertIn("report.target", csv_text)
        self.assertIn("'=formula-injection", csv_text)

    def test_generate_report_all_formats(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = generate_report(
                Path(tmp), "alice", "profile-intelligence", self.DATA,
                formats=("txt", "json", "csv", "html"),
                timestamp="20261227T120000Z",
            )
            self.assertEqual(len(paths), 4)
            for path in paths:
                self.assertTrue(path.is_file())
            payload = json.loads(
                [p for p in paths if p.suffix == ".json"][0]
                .read_text(encoding="utf-8")
            )
            self.assertEqual(payload["target"], "@alice")
            self.assertTrue(payload["limitations"])


class ReportSearchFilterTests(unittest.TestCase):
    def _seed(self, tmp: str) -> None:
        generate_report(
            Path(tmp), "alice", "profile-intelligence",
            {"followers": 10, "unavailable_fields": {"bio": "login_required"}},
            formats=("json", "txt"), timestamp="20261201T000000Z",
        )
        generate_report(
            Path(tmp), "alice", "profile-intelligence",
            {"followers": 10, "unavailable_fields": {"bio": "login_required"}},
            formats=("json",), timestamp="20261202T000000Z",
        )
        generate_report(
            Path(tmp), "bob", "public-information",
            {"links": []}, formats=("json",),
            timestamp="20261203T000000Z",
        )

    def test_records_and_filters(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._seed(tmp)
            records = report_records(Path(tmp))
            self.assertEqual(len(records), 4)
            self.assertEqual(
                len(filter_reports(Path(tmp), username="@alice")), 3
            )
            self.assertEqual(
                len(filter_reports(Path(tmp), fmt="json")), 3
            )
            self.assertEqual(
                len(filter_reports(
                    Path(tmp), report_type="public-information")), 1
            )
            self.assertEqual(
                len(filter_reports(
                    Path(tmp), availability="has_unavailable")), 2
            )
            self.assertEqual(
                len(filter_reports(Path(tmp), availability="complete")), 1
            )
            oldest = filter_reports(Path(tmp), sort="oldest")
            self.assertLessEqual(
                oldest[0]["modified_at"], oldest[-1]["modified_at"]
            )

    def test_duplicate_records_by_content(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "alice" / "reports"
            folder.mkdir(parents=True)
            content = '{"data": {"followers": 10}}\n'
            (folder / "alice-profile-intelligence-20261201T000000Z.json") \
                .write_text(content, encoding="utf-8")
            (folder / "alice-profile-intelligence-20261202T000000Z.json") \
                .write_text(content, encoding="utf-8")
            (folder / "alice-other-20261203T000000Z.json") \
                .write_text('{"data": {}}\n', encoding="utf-8")
            duplicates = filter_reports(Path(tmp), duplicates_only=True)
            self.assertEqual(len(duplicates), 2)


class ChangeTrackingTests(unittest.TestCase):
    def test_classify_distinguishes_unavailable_from_changed(self):
        older = dict(PROFILE)
        newer = dict(PROFILE, followers=1250, biography="")
        classified = classify_snapshot_diff(
            older, newer,
            older_unavailable={"posts": "unavailable"},
            newer_unavailable={"biography": "login_required",
                               "posts": "unavailable"},
        )
        self.assertEqual(classified["followers"]["status"], "changed")
        self.assertEqual(classified["followers"]["delta"], 250)
        self.assertEqual(
            classified["biography"]["status"], "newly_unavailable"
        )
        self.assertEqual(classified["posts"]["status"], "missing_evidence")
        self.assertEqual(classified["username"]["status"], "unchanged")

    def test_latest_diff_never_claims_unavailable_as_change(self):
        with tempfile.TemporaryDirectory() as tmp:
            save_snapshot(Path(tmp), PROFILE, timestamp="20261201T000000Z")
            newer = dict(
                PROFILE, biography="",
                unavailable_fields={"biography": "login_required"},
            )
            save_snapshot(Path(tmp), newer, timestamp="20261202T000000Z")
            diff = latest_diff(Path(tmp), PROFILE["username"])
            self.assertIsNotNone(diff)
            self.assertNotIn("biography", diff["changes"])
            self.assertEqual(
                diff["field_status"]["biography"]["status"],
                "newly_unavailable",
            )

    def test_clear_snapshots_explicit_cleanup(self):
        with tempfile.TemporaryDirectory() as tmp:
            save_snapshot(Path(tmp), PROFILE, timestamp="20261201T000000Z")
            save_snapshot(Path(tmp), PROFILE, timestamp="20261202T000000Z")
            self.assertEqual(
                clear_snapshots(Path(tmp), PROFILE["username"]), 2
            )
            self.assertEqual(
                list_snapshots(Path(tmp), PROFILE["username"]), []
            )

    def test_invalid_inputs_safe(self):
        self.assertEqual(analyze_links([None, 42, ""])["unique"], 0)
        self.assertEqual(compare_text(None, None)["status"], "missing")
        self.assertEqual(metadata_completeness({})["total_fields"], 0)


if __name__ == "__main__":
    unittest.main()
