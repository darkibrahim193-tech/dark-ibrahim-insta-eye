"""Public contact and link extraction with confidence indicators.

Only text the profile owner published publicly (bio, captions) is
scanned. Every result carries a confidence level and the reason for
it, so publicly listed contacts are clearly distinguished from
lower-confidence matches.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, List
from urllib.parse import urlparse

EMAIL_RE = re.compile(
    r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,24}"
)
# Phone candidates must show phone structure: an international prefix,
# or grouped digits separated by spaces/dashes/parentheses. A bare run
# of digits (dates, IDs, counters) is not accepted on its own.
PHONE_CANDIDATE_RE = re.compile(
    r"(?:\+\d{1,3}[\s\-.]?)?(?:\(\d{2,5}\)[\s\-.]?)?"
    r"\d{2,6}(?:[\s\-.]\d{2,6}){1,4}"
    r"|\+?\d{7,15}"
)
URL_RE = re.compile(r"https?://[^\s<>\]\)\"']+|www\.[^\s<>\]\)\"']+")
HASHTAG_RE = re.compile(r"#([A-Za-z0-9_]+)")
MENTION_RE = re.compile(r"@([A-Za-z0-9._]{1,30})")
_DATE_RE = re.compile(r"^\d{4}[-/.]\d{1,2}[-/.]\d{1,2}$|^\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}$")


@dataclass(frozen=True)
class Contact:
    """One extracted contact with its confidence assessment."""

    value: str
    kind: str  # "email" or "phone"
    confidence: str  # "high" or "medium"
    reason: str
    source: str  # where it was publicly listed, e.g. "bio" / "caption"

    def to_dict(self) -> Dict[str, str]:
        return {
            "value": self.value,
            "kind": self.kind,
            "confidence": self.confidence,
            "reason": self.reason,
            "source": self.source,
        }


def _valid_email(email: str) -> bool:
    local, _, domain = email.partition("@")
    if not local or local.startswith(".") or local.endswith(".") or ".." in local:
        return False
    labels = domain.split(".")
    if len(labels) < 2 or any(not label for label in labels):
        return False
    if any(label.startswith("-") or label.endswith("-") for label in labels):
        return False
    tld = labels[-1]
    return tld.isalpha() and 2 <= len(tld) <= 24


def extract_emails(text: str, source: str = "bio") -> List[Contact]:
    """Extract validated, lowercased, deduplicated emails from text."""
    found: Dict[str, Contact] = {}
    for match in EMAIL_RE.findall(text or ""):
        email = match.strip().strip(".").lower()
        if not _valid_email(email):
            continue
        found[email] = Contact(
            value=email,
            kind="email",
            confidence="high",
            reason=f"publicly listed in {source}, valid email format",
            source=source,
        )
    return [found[key] for key in sorted(found)]


def normalize_phone(raw: str) -> str:
    """Normalize a phone candidate to ``+digits`` or plain digits."""
    text = raw.strip()
    digits = re.sub(r"\D", "", text)
    if text.startswith("+"):
        return "+" + digits
    if digits.startswith("00") and len(digits) > 9:
        return "+" + digits[2:]
    return digits


def _assess_phone(raw: str) -> tuple[str, str] | None:
    """Return (confidence, reason) for a candidate, or None to reject."""
    text = raw.strip()
    if _DATE_RE.match(text):
        return None
    digits = re.sub(r"\D", "", text)
    if not (7 <= len(digits) <= 15):
        return None
    if len(set(digits)) == 1:
        return None  # 1111111-style filler
    has_plus = text.startswith("+")
    has_grouping = bool(re.search(r"[\s\-().]", text))
    if has_plus and has_grouping:
        return "high", "international format with grouped digits"
    if has_plus:
        return "high", "international format with country code"
    if has_grouping:
        return "medium", "grouped digit pattern matching a phone number"
    # Bare digit run: only accept lengths typical of a full national
    # number, and mark it medium because IDs can look similar.
    if 10 <= len(digits) <= 11 and digits.startswith("0"):
        return "medium", "national number length starting with 0"
    return None


def extract_phones(text: str, source: str = "bio") -> List[Contact]:
    """Extract validated, normalized, deduplicated phones from text."""
    found: Dict[str, Contact] = {}
    for match in PHONE_CANDIDATE_RE.findall(text or ""):
        assessed = _assess_phone(match)
        if assessed is None:
            continue
        confidence, reason = assessed
        normalized = normalize_phone(match)
        existing = found.get(normalized)
        if existing and existing.confidence == "high":
            continue
        found[normalized] = Contact(
            value=normalized,
            kind="phone",
            confidence=confidence,
            reason=f"publicly listed in {source}; {reason}",
            source=source,
        )
    return [found[key] for key in sorted(found)]


def extract_contacts(text: str, source: str = "bio") -> List[Contact]:
    """Extract emails and phones from one public text block."""
    return extract_emails(text, source) + extract_phones(text, source)


def extract_links(text: str) -> List[Dict[str, str]]:
    """Extract public links with scheme/domain analysis."""
    links: Dict[str, Dict[str, str]] = {}
    for raw in URL_RE.findall(text or ""):
        url = raw.rstrip(".,;:!?")
        parse_target = url if "://" in url else "https://" + url
        parsed = urlparse(parse_target)
        domain = (parsed.hostname or "").lower()
        if not domain or "." not in domain:
            continue
        links[url] = {
            "url": url,
            "scheme": parsed.scheme or "https",
            "domain": domain,
            "path": parsed.path or "/",
        }
    return [links[key] for key in sorted(links)]


def analyze_bio(bio: str, external_url: str = "") -> Dict[str, object]:
    """Analyze a public biography: contacts, links, hashtags, mentions."""
    text = bio or ""
    links = extract_links(text)
    if external_url:
        for link in extract_links(external_url):
            if link["url"] not in {item["url"] for item in links}:
                links.append(link)
    hashtags = sorted({tag.lower() for tag in HASHTAG_RE.findall(text)})
    mentions = sorted(
        {name.lower().rstrip(".") for name in MENTION_RE.findall(text)}
    )
    contacts = extract_contacts(text, source="bio")
    return {
        "bio_length": len(text),
        "word_count": len(text.split()),
        "emails": [c.to_dict() for c in contacts if c.kind == "email"],
        "phones": [c.to_dict() for c in contacts if c.kind == "phone"],
        "links": links,
        "hashtags": hashtags,
        "mentions": mentions,
    }
