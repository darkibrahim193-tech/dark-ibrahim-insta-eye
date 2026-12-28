# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Email/phone/link extraction accuracy and false-positive tests."""

import unittest

from insta_eye.extract import (
    analyze_bio,
    extract_contacts,
    extract_emails,
    extract_links,
    extract_phones,
    normalize_phone,
)


class EmailTests(unittest.TestCase):
    def test_extracts_and_normalizes(self):
        contacts = extract_emails("Contact: Dark.Ibrahim@Gmail.COM or info@Example.org.")
        values = [c.value for c in contacts]
        self.assertEqual(values, ["dark.ibrahim@gmail.com", "info@example.org"])
        self.assertTrue(all(c.confidence == "high" for c in contacts))
        self.assertTrue(all("publicly listed" in c.reason for c in contacts))

    def test_dedupes_case_insensitively(self):
        contacts = extract_emails("a@b.com A@B.COM a@b.com")
        self.assertEqual(len(contacts), 1)

    def test_rejects_invalid_emails(self):
        contacts = extract_emails("not-an-email @missing.com a@b a@.com x@y..com")
        self.assertEqual(contacts, [])


class PhoneTests(unittest.TestCase):
    def test_international_number_high_confidence(self):
        contacts = extract_phones("WhatsApp +880 1712-345678 for work")
        self.assertEqual(len(contacts), 1)
        self.assertEqual(contacts[0].value, "+8801712345678")
        self.assertEqual(contacts[0].confidence, "high")

    def test_grouped_number_medium_confidence(self):
        contacts = extract_phones("Call 01712 345 678")
        self.assertEqual(len(contacts), 1)
        self.assertEqual(contacts[0].confidence, "medium")

    def test_rejects_dates_ids_and_counters(self):
        text = (
            "Joined 2024-01-15, event 15/06/2025, user id 123456789012, "
            "684000000 followers, code 1111111, year 2026"
        )
        self.assertEqual(extract_phones(text), [])

    def test_normalize_phone(self):
        self.assertEqual(normalize_phone("+880 1712-345678"), "+8801712345678")
        self.assertEqual(normalize_phone("00880 1712345678"), "+8801712345678")

    def test_dedupes_same_number(self):
        contacts = extract_phones("+8801712345678 and +880 1712-345678")
        self.assertEqual(len(contacts), 1)


class BioAnalysisTests(unittest.TestCase):
    def test_analyze_bio(self):
        bio = (
            "Cyber Security Expert #BugHunter @dark.ibrahim "
            "mail me: hello@example.com visit https://example.com/about"
        )
        result = analyze_bio(bio, "https://darkibrahim193-tech.github.io/")
        self.assertEqual(result["hashtags"], ["bughunter"])
        self.assertIn("dark.ibrahim", result["mentions"])
        self.assertEqual(len(result["emails"]), 1)
        domains = {link["domain"] for link in result["links"]}
        self.assertEqual(domains, {"example.com", "darkibrahim193-tech.github.io"})

    def test_extract_links(self):
        links = extract_links("see www.example.org/page and https://x.io/a.")
        self.assertEqual(len(links), 2)
        self.assertEqual(links[0]["scheme"], "https")

    def test_extract_contacts_combines(self):
        contacts = extract_contacts("a@b.com +880 1712-345678", source="caption")
        self.assertEqual({c.kind for c in contacts}, {"email", "phone"})
        self.assertTrue(all(c.source == "caption" for c in contacts))


if __name__ == "__main__":
    unittest.main()
