# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Public contact and link extraction with confidence indicators.

Only text the profile owner published publicly (bio, captions) is
scanned. Every result carries a confidence level and the reason for
it, so publicly listed contacts are clearly distinguished from
lower-confidence matches. Obscured or encoded contact text is
reported only as written; it is never guessed or deobfuscated.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple, TypedDict
from urllib.parse import urlparse

from .analysis import analyze_links, normalize_url


class BioAnalysis(TypedDict):
    """Structured result of :func:`analyze_bio` (internal interface)."""

    bio_length: int
    word_count: int
    emails: List[Dict[str, Any]]
    phones: List[Dict[str, Any]]
    links: List[Dict[str, str]]
    link_intelligence: Dict[str, Any]
    hashtags: List[str]
    mentions: List[str]
    counts: Dict[str, int]
    truncated: Dict[str, bool]
    input_length: int
    text_truncated: bool


# Bounded local part / labels plus token boundaries: an unbounded
# pattern backtracks quadratically on long letter/dot runs in
# untrusted caption text, and a local part over 64 characters is
# not a valid mailbox anyway (RFC 5321), so it is never truncated
# into a shorter, wrong address.
EMAIL_RE = re.compile(
    r"(?<![A-Za-z0-9._%+\-])[A-Za-z0-9._%+\-]{1,64}"
    r"@(?:[A-Za-z0-9\-]{1,63}\.)+[A-Za-z]{2,24}(?![A-Za-z0-9\-])"
)
# Kept for compatibility; phone scanning itself tokenizes digit
# groups (see _phone_sequences) so adjacent numbers, truncated
# groups and range/date look-alikes are handled exactly.
PHONE_CANDIDATE_RE = re.compile(
    r"(?:\+\d{1,3}[\s\-.]?)?(?:\(\d{2,5}\)[\s\-.]?)?"
    r"\d{2,7}(?:[\s\-.]\d{2,7}){1,4}"
    r"|\+?\d{7,15}"
)
URL_RE = re.compile(
    r"https?://[^\s<>\"'{}|\\^`]+|www\.[^\s<>\"'{}|\\^`]+"
)
# A hashtag is a public tag token in any script (Bengali and
# accented tags are real tags, never truncated to their ASCII
# prefix); sentence punctuation and symbols end the token.
HASHTAG_RE = re.compile(
    r"(?<![\w#])#([^\s#@.,;:!?()\[\]{}<>\"'/\\|&*+=~`$%^]+)"
)
MENTION_RE = re.compile(r"(?<![\w@.])@([A-Za-z0-9._]+)")
_DATE_RE = re.compile(
    r"^\d{4}[-/. ]\d{1,2}[-/. ]\d{1,2}$"
    r"|^\d{1,2}[-/. ]\d{1,2}[-/. ]\d{2,4}$"
    r"|^\d{4}[-/. ]\d{1,2}[-/. ]\d{1,2}[-/. ]\d{1,2}([:/. ]\d{1,2})*$"
)
# A publicly listed WhatsApp link carries the owner's number in
# the open (wa.me/<international number>); it is reported like any
# other explicitly listed contact. The link is never visited.
_WHATSAPP_RE = re.compile(
    r"(?:wa\.me/|(?:api\.)?whatsapp\.com/send\?phone=)"
    r"(\+?\d{7,15})(?!\d)",
    re.IGNORECASE,
)
_GROUP_RE = re.compile(r"\(\d{1,7}\)|\d+")
_SEPARATOR_RE = re.compile(r"\s*[-.]\s*|\s+")

MAX_TEXT_CHARS = 100_000
MAX_CONTACTS_PER_TEXT = 200
MAX_LINKS_PER_TEXT = 200
MAX_URL_CHARS = 2048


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


def _ascii_digits(text: str) -> str:
    """Transliterate decimal digits from any script to ASCII.

    Owners often write numbers with Bengali, Arabic-Indic or
    fullwidth digits; those are the same publicly listed number,
    so they normalize (and deduplicate) with the ASCII form
    instead of being reported in a mixed script or truncated.
    """
    if text.isascii():
        return text
    return "".join(
        str(unicodedata.decimal(ch)) if ch.isdecimal() else ch
        for ch in text
    )


def _bounded(text: object) -> str:
    """Cap untrusted text before regex scanning (resource bound).

    When the cap cuts the text, the partial final token is
    dropped: a phone, email or tag sliced in half at the bound
    must never be reported as a shorter, different value.
    """
    if not isinstance(text, str):
        return ""
    if len(text) <= MAX_TEXT_CHARS:
        return _ascii_digits(text)
    cut = text[:MAX_TEXT_CHARS]
    boundary = max(cut.rfind(ch) for ch in " \t\r\n")
    if boundary > 0:
        cut = cut[:boundary]
    return _ascii_digits(cut)


_URL_CREDENTIALS_RE = re.compile(r"(://)[^/\s@]*:[^/\s@]*@")


def _without_url_credentials(text: str) -> str:
    """Blank URL userinfo so a password is never read as a contact."""
    return _URL_CREDENTIALS_RE.sub(r"\1", text)


def _valid_email(email: str) -> bool:
    if len(email) > 254:
        return False
    local, _, domain = email.partition("@")
    if not local or len(local) > 64:
        return False
    if local.startswith(".") or local.endswith(".") or ".." in local:
        return False
    labels = domain.split(".")
    if len(labels) < 2 or any(not label for label in labels):
        return False
    if any(len(label) > 63 for label in labels):
        return False
    if any(label.startswith("-") or label.endswith("-") for label in labels):
        return False
    tld = labels[-1]
    return tld.isalpha() and 2 <= len(tld) <= 24


def _emails_all(text: str, source: str = "bio") -> List[Contact]:
    found: Dict[str, Contact] = {}
    for match in EMAIL_RE.findall(
        _without_url_credentials(_bounded(text))
    ):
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


def extract_emails(text: str, source: str = "bio") -> List[Contact]:
    """Extract validated, lowercased, deduplicated emails from text."""
    return _emails_all(text, source)[:MAX_CONTACTS_PER_TEXT]


def normalize_phone(raw: str) -> str:
    """Normalize a phone candidate to ``+digits`` or plain digits."""
    text = _ascii_digits(raw.strip())
    digits = re.sub(r"\D", "", text)
    if text.startswith("+"):
        return "+" + digits
    if digits.startswith("00") and len(digits) > 9:
        return "+" + digits[2:]
    return digits


def phone_dedupe_key(value: str) -> str:
    """Canonical key so one number listed in two forms merges.

    The Bangladesh national form (``01...``), the bare country
    form (``8801...``) and the international form
    (``+8801...``) are the same publicly listed number; other
    values key on their digits so ``+`` spelling never duplicates.
    """
    digits = re.sub(r"\D", "", _ascii_digits(value))
    if len(digits) == 11 and digits.startswith("01"):
        return "880" + digits[1:]
    if value.startswith("+") or (
        len(digits) == 13 and digits.startswith("880")
    ):
        return digits
    return value


def _assess_phone(
    raw: str,
    groups: Optional[Sequence[str]] = None,
    separators: Optional[Sequence[str]] = None,
) -> Optional[Tuple[str, str]]:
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
    if has_plus:
        # A country code never starts with 0, and a full
        # international number is at least 8 digits.
        if digits.startswith("0") or len(digits) < 8:
            return None
        if has_grouping:
            return "high", "international format with grouped digits"
        return "high", "international format with country code"
    if digits.startswith("00") and len(digits) > 9:
        international = digits[2:]
        if international.startswith("0") or len(international) < 8:
            return None
        return "high", "international format with 00 country prefix"
    if has_grouping:
        # Short grouped runs are prices, year ranges, opening
        # hours and counters far more often than phone numbers;
        # a grouped national number is at least 9 digits.
        if len(digits) < 9:
            return None
        if groups is not None and separators is not None:
            if (
                len(groups) == 4
                and all(sep == "." for sep in separators)
                and all(len(group) <= 3 for group in groups)
            ):
                return None  # dotted-quad address, not a phone
            if (
                len(groups) == 2
                and separators[0] == "."
                and len(groups[1]) == 2
            ):
                return None  # decimal amount, not a phone
            if (
                len(groups) == 2
                and len(groups[0]) == len(groups[1]) >= 4
                and not groups[0].startswith("0")
                and not groups[1].startswith("0")
                and groups[1] > groups[0]
            ):
                return None  # ascending range, not a phone
        return "medium", "grouped digit pattern matching a phone number"
    # Bare digit run: only accept lengths typical of a full national
    # number, and mark it medium because IDs can look similar.
    if 10 <= len(digits) <= 11 and digits.startswith("0"):
        return "medium", "national number length starting with 0"
    return None


def _phone_sequences(
    text: str,
) -> List[Tuple[bool, List[Tuple[str, str, str]]]]:
    """Maximal digit-group sequences with their ``+`` flag.

    A sequence is groups joined by single separators (space,
    dash or dot). Sequences glued to a letter, ``#``, ``@``,
    ``_`` or ``/`` are identifiers, hashtags, mentions, email
    local parts or URL path segments, never a listed phone
    number, and are dropped whole.
    """
    sequences: List[Tuple[bool, List[Tuple[str, str, str]]]] = []
    groups: List[Tuple[str, str, str]] = []
    plus = False
    start = 0
    end = 0

    def close() -> None:
        if not groups:
            return
        before_at = start - 2 if plus else start - 1
        before = text[before_at] if before_at >= 0 else ""
        after = text[end] if end < len(text) else ""
        if before.isalnum() or before in "#@_/":
            return
        if after.isalnum() or after == "_":
            return
        sequences.append((plus, list(groups)))

    for match in _GROUP_RE.finditer(text):
        raw = match.group(0)
        digits = re.sub(r"\D", "", raw)
        gap = text[end:match.start()] if groups else ""
        if groups and _SEPARATOR_RE.fullmatch(gap):
            groups.append((digits, raw, gap))
        else:
            close()
            groups = [(digits, raw, "")]
            start = match.start()
            plus = start > 0 and text[start - 1] == "+"
        end = match.end()
    close()
    return sequences


def _sequence_contacts(
    plus: bool,
    groups: List[Tuple[str, str, str]],
    source: str,
) -> List[Contact]:
    """Best segmentation of one sequence into phone numbers.

    Dynamic programming over digit groups: a chunk is a valid
    phone (7-15 digits, at most 6 groups), groups may be skipped
    (a year before a number), and the segmentation covering the
    most phone-like digits wins, so two numbers written side by
    side are both reported and neither is truncated.
    """
    count = len(groups)
    # best[i] = (score, covered digits, chunks from i)
    best: List[Tuple[int, int, List[Contact]]] = [
        (0, 0, []) for _ in range(count + 1)
    ]
    for index in range(count - 1, -1, -1):
        chosen = best[index + 1]  # skip this group
        digits_total = 0
        for end in range(index, min(count, index + 6)):
            digits_total += len(groups[end][0])
            if digits_total > 15:
                break
            if digits_total < 7:
                continue
            # A chunk may not start or end inside a dotted run
            # (address / decimal), only at its real boundaries.
            if index > 0 and groups[index][2] == ".":
                continue
            if end + 1 < count and groups[end + 1][2] == ".":
                continue
            chunk = groups[index:end + 1]
            raw = "".join(
                (group[2] if offset else "") + group[1]
                for offset, group in enumerate(chunk)
            )
            if plus and index == 0:
                raw = "+" + raw
            assessed = _assess_phone(
                raw,
                [group[0] for group in chunk],
                [group[2] for group in chunk[1:]],
            )
            if assessed is None:
                continue
            confidence, reason = assessed
            score = digits_total
            if raw.startswith(("+", "0", "(")):
                score += 6
            if confidence == "high":
                score += 4
            rest = best[end + 1]
            candidate = (
                score + rest[0],
                digits_total + rest[1],
                [
                    Contact(
                        value=normalize_phone(raw),
                        kind="phone",
                        confidence=confidence,
                        reason=(
                            f"publicly listed in {source}; {reason}"
                        ),
                        source=source,
                    )
                ] + rest[2],
            )
            if candidate[:2] > chosen[:2]:
                chosen = candidate
        best[index] = chosen
    return best[0][2]


def merge_contacts(contacts: Sequence[Contact]) -> List[Contact]:
    """Deduplicate contacts, merging every source they were in.

    The same value listed in the bio and a caption is one contact
    whose source names both places; the highest-confidence form
    (international over national) is the one displayed.
    """
    merged: Dict[Tuple[str, str], List[Contact]] = {}
    order: List[Tuple[str, str]] = []
    for contact in contacts:
        key = (
            contact.kind,
            phone_dedupe_key(contact.value)
            if contact.kind == "phone"
            else contact.value,
        )
        if key not in merged:
            merged[key] = []
            order.append(key)
        merged[key].append(contact)
    result: List[Contact] = []
    for key in order:
        entries = merged[key]
        chosen = max(
            entries,
            key=lambda c: (c.confidence == "high", c.value.startswith("+")),
        )
        sources: List[str] = []
        for entry in entries:
            for name in entry.source.split(", "):
                if name and name not in sources:
                    sources.append(name)
        source = ", ".join(sources)
        reason = chosen.reason
        if len(sources) > 1:
            detail = reason
            for marker in ("; ", ", "):
                if marker in detail:
                    detail = detail.split(marker, 1)[1]
                    break
            reason = f"publicly listed in {source}; {detail}"
        result.append(
            Contact(
                value=chosen.value,
                kind=chosen.kind,
                confidence=chosen.confidence,
                reason=reason,
                source=source,
            )
        )
    return sorted(result, key=lambda c: (c.kind, c.value))


def _phones_all(text: str, source: str = "bio") -> List[Contact]:
    bounded = _without_url_credentials(_bounded(text))
    found: List[Contact] = []
    for plus, groups in _phone_sequences(bounded):
        found.extend(_sequence_contacts(plus, groups, source))
    for match in _WHATSAPP_RE.finditer(bounded):
        digits = re.sub(r"\D", "", match.group(1))
        if len(digits) < 8 or digits.startswith("0"):
            continue
        found.append(
            Contact(
                value="+" + digits,
                kind="phone",
                confidence="high",
                reason=(
                    f"publicly listed in {source} WhatsApp link; "
                    "international format with country code"
                ),
                source=source,
            )
        )
    return merge_contacts(found)


def extract_phones(text: str, source: str = "bio") -> List[Contact]:
    """Extract validated, normalized, deduplicated phones from text."""
    return _phones_all(text, source)[:MAX_CONTACTS_PER_TEXT]


def extract_contacts(text: str, source: str = "bio") -> List[Contact]:
    """Extract emails and phones from one public text block."""
    return extract_emails(text, source) + extract_phones(text, source)


def _link_candidates(text: str) -> List[str]:
    """Raw link spellings in the text, valid or malformed."""
    candidates: List[str] = []
    for raw in URL_RE.findall(_bounded(text)):
        if len(raw) > MAX_URL_CHARS:
            continue
        if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in raw):
            continue  # control characters never reach a report
        url = raw.rstrip(".,;:!?")
        while url.endswith(")") and url.count(")") > url.count("("):
            url = url[:-1].rstrip(".,;:!?")
        while url.endswith("]") and url.count("]") > url.count("["):
            url = url[:-1].rstrip(".,;:!?")
        if url:
            candidates.append(url)
    return candidates


def _links_all(text: str) -> List[Dict[str, str]]:
    """Every valid public link in the text, deduplicated by spelling.

    A candidate is listed only when ``normalize_url`` accepts it,
    so the link list and the link intelligence summary can never
    disagree, an invalid IPv6/port/host spelling cannot crash or
    pose as a link, and a link with embedded credentials is
    never listed (or saved) with its secret.
    """
    links: Dict[str, Dict[str, str]] = {}
    for url in _link_candidates(text):
        info = normalize_url(url)
        if not info["valid"]:
            continue
        parse_target = url if "://" in url else "https://" + url
        try:
            parsed = urlparse(parse_target)
        except ValueError:
            continue
        links[url] = {
            "url": url,
            "scheme": info["scheme"],
            "domain": info["domain"],
            "path": parsed.path or "/",
        }
    return [links[key] for key in sorted(links)]


def extract_links(text: str) -> List[Dict[str, str]]:
    """Extract public links with scheme/domain analysis."""
    return _links_all(text)[:MAX_LINKS_PER_TEXT]


def analyze_bio(
    bio: str, external_url: str = "", source: str = "bio"
) -> BioAnalysis:
    """Analyze public text: contacts, links, hashtags, mentions.

    ``source`` labels where the text came from (``"bio"`` for a
    profile biography, ``"pasted public text"`` for text the
    operator pasted into module 12) so every contact and link in
    the result carries its real origin. Contacts listed in the
    external link itself (for example a public WhatsApp link)
    are included with source ``"external link"``, exactly as in
    module 5, and a malformed external link is reported as
    malformed instead of silently vanishing. Every list is
    bounded for display, and ``counts``/``truncated`` state the
    exact total behind each bound. Links are categorized from
    the text only and are never visited.
    """
    input_length = len(bio) if isinstance(bio, str) else 0
    text = _bounded(bio)
    if not isinstance(external_url, str):
        external_url = ""
    if not isinstance(source, str) or not source.strip():
        source = "bio"
    source = "".join(
        ch for ch in source if ord(ch) >= 0x20 and ord(ch) != 0x7F
    ).strip()[:60] or "bio"
    links_all = _links_all(text)
    link_items: List[Dict[str, str]] = [
        {"url": url, "source": source}
        for url in _link_candidates(text)
    ]
    external_contacts: List[Contact] = []
    external = external_url.strip()
    if external:
        if "://" in external or external.startswith("www."):
            candidate = external
        elif re.match(r"^[A-Za-z][A-Za-z0-9+.\-]*:", external) and not re.match(
            r"^[^/:\s]+:\d+(?:/|$)", external
        ):
            # A scheme-like value (javascript:, mailto:, ftp:) is
            # passed through so it is reported malformed with its
            # reason, never rewritten into a plausible web link.
            candidate = external
        else:
            candidate = "https://" + external
        link_items.append({"url": candidate, "source": "external link"})
        known = {item["url"] for item in links_all}
        for link in _links_all(candidate):
            if link["url"] not in known:
                links_all.append(link)
                known.add(link["url"])
        external_contacts = (
            _emails_all(candidate, "external link")
            + _phones_all(candidate, "external link")
        )
    # Hashtags and mentions are read from the text itself: a URL
    # fragment or path segment and an email domain are not tags
    # or mentions, so links and emails are blanked first.
    tag_text = EMAIL_RE.sub(" ", URL_RE.sub(" ", text))
    hashtags_all = sorted({
        tag.casefold()
        for tag in HASHTAG_RE.findall(tag_text)
        if len(tag) <= 100
        and any(ch.isalnum() or ch == "_" for ch in tag)
        and (tag[0].isalnum() or tag[0] == "_")
    })
    mentions_all = sorted({
        name
        for raw_name in MENTION_RE.findall(tag_text)
        for name in [raw_name.rstrip(".").lower()]
        if 1 <= len(name) <= 30
        and not name.startswith(".")
        and ".." not in name
    })
    contacts_all = merge_contacts(
        _emails_all(text, source=source)
        + _phones_all(text, source=source)
        + external_contacts
    )
    emails_all = [c for c in contacts_all if c.kind == "email"]
    phones_all = [c for c in contacts_all if c.kind == "phone"]
    counts = {
        "emails": len(emails_all),
        "phones": len(phones_all),
        "links": len(links_all),
        "hashtags": len(hashtags_all),
        "mentions": len(mentions_all),
    }
    truncated = {
        "emails": len(emails_all) > MAX_CONTACTS_PER_TEXT,
        "phones": len(phones_all) > MAX_CONTACTS_PER_TEXT,
        "links": len(links_all) > MAX_LINKS_PER_TEXT,
        "hashtags": len(hashtags_all) > MAX_CONTACTS_PER_TEXT,
        "mentions": len(mentions_all) > MAX_CONTACTS_PER_TEXT,
    }
    return {
        "bio_length": len(text),
        "word_count": len(text.split()),
        "emails": [
            c.to_dict() for c in emails_all[:MAX_CONTACTS_PER_TEXT]
        ],
        "phones": [
            c.to_dict() for c in phones_all[:MAX_CONTACTS_PER_TEXT]
        ],
        "links": links_all[:MAX_LINKS_PER_TEXT],
        "link_intelligence": analyze_links(link_items),
        "hashtags": hashtags_all[:MAX_CONTACTS_PER_TEXT],
        "mentions": mentions_all[:MAX_CONTACTS_PER_TEXT],
        "counts": counts,
        "truncated": truncated,
        "input_length": input_length,
        "text_truncated": input_length > MAX_TEXT_CHARS,
    }
