# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Deterministic, explainable analysis of public profile data.

Every result here is produced by transparent rules over data the
operator already collected legitimately (public profile fields,
public bio/link text, local snapshots and reports). Nothing in
this module makes a network request, visits a link, infers a
sensitive personal attribute, or claims that similar public
fields prove two accounts belong to the same person.
"""

from __future__ import annotations

import difflib
import ipaddress
import re
from decimal import Decimal, localcontext
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple
from urllib.parse import parse_qsl, urlencode, urlparse

MAX_LINK_ITEMS = 500
MAX_TEXT_COMPARE_CHARS = 5000
SIMILARITY_THRESHOLD = 0.85

SIMILARITY_NOTE = (
    "Similarity of public fields is an observation only; it does "
    "not prove the accounts belong to the same person."
)

# Transparent domain rules: exact domain or any subdomain of it.
# The category describes the destination service type only; the
# link itself is never visited.
_DOMAIN_RULES: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("social", (
        "instagram.com", "facebook.com", "fb.com", "twitter.com",
        "x.com", "tiktok.com", "linkedin.com", "threads.net",
        "snapchat.com", "pinterest.com", "reddit.com",
    )),
    ("video", (
        "youtube.com", "youtu.be", "vimeo.com", "twitch.tv",
        "dailymotion.com",
    )),
    ("messaging", (
        "t.me", "telegram.me", "wa.me", "whatsapp.com",
        "m.me", "discord.gg", "discord.com", "signal.org",
    )),
    ("shortener", (
        "bit.ly", "tinyurl.com", "t.co", "goo.gl", "ow.ly",
        "is.gd", "cutt.ly", "rebrand.ly", "shorturl.at",
    )),
    ("code", (
        "github.com", "github.io", "gitlab.com", "bitbucket.org",
    )),
    ("commerce", (
        "amazon.com", "ebay.com", "etsy.com", "shopify.com",
        "daraz.com.bd",
    )),
    ("link_hub", (
        "linktr.ee", "beacons.ai", "bio.link", "campsite.bio",
        "lnk.bio",
    )),
)

_TRACKING_PARAMS = frozenset({
    "utm_source", "utm_medium", "utm_campaign", "utm_term",
    "utm_content", "fbclid", "gclid", "igshid", "igsh", "mc_cid",
    "mc_eid", "ref_src",
})

_HOST_RE = re.compile(
    r"^(?=.{1,253}$)[a-z0-9](?:[a-z0-9-]*[a-z0-9])?"
    r"(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+$"
)


def categorize_domain(domain: str) -> Tuple[str, str]:
    """Return ``(category, rule)`` for a domain, by documented rules."""
    host = str(domain or "").strip().lower().rstrip(".")
    if host.startswith("www."):
        host = host[4:]
    for category, domains in _DOMAIN_RULES:
        for known in domains:
            if host == known or host.endswith("." + known):
                return category, f"domain matches {known}"
    return "other", "no category rule matched"


def normalize_url(raw: object) -> Dict[str, Any]:
    """Normalize one public link without ever visiting it.

    Returns a dict with ``valid``, ``normalized``, ``domain``,
    ``scheme`` and ``malformed_reason``. Normalization lowercases
    scheme/host, drops a leading ``www.``, removes default ports,
    tracking parameters and fragments, sorts remaining query
    parameters and strips a trailing slash (except the root), so
    duplicate detection compares destinations, not spellings.
    """
    result: Dict[str, Any] = {
        "valid": False,
        "normalized": "",
        "domain": "",
        "scheme": "",
        "malformed_reason": "",
    }
    if not isinstance(raw, str) or not raw.strip():
        result["malformed_reason"] = "empty or not text"
        return result
    text = raw.strip().rstrip(".,;:!?")
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in text):
        result["malformed_reason"] = "contains control characters"
        return result
    if " " in text:
        result["malformed_reason"] = "contains spaces"
        return result
    if "://" not in text:
        scheme_match = re.match(
            r"^([A-Za-z][A-Za-z0-9+.\-]*):", text
        )
        if scheme_match and not re.match(
            r"^[^/:\s]+:\d+(?:/|$)", text
        ):
            result["malformed_reason"] = (
                f"unsupported scheme: {scheme_match.group(1).lower()}"
            )
            return result
    candidate = text if "://" in text else "https://" + text
    try:
        parsed = urlparse(candidate)
        port = parsed.port
    except ValueError:
        result["malformed_reason"] = "unparseable URL or port"
        return result
    scheme = (parsed.scheme or "").lower()
    if scheme not in ("http", "https"):
        result["malformed_reason"] = f"unsupported scheme: {scheme or 'none'}"
        return result
    if parsed.username or parsed.password:
        result["malformed_reason"] = "contains embedded credentials"
        return result
    host = (parsed.hostname or "").lower().rstrip(".")
    is_ip_literal = False
    if host:
        try:
            host = str(ipaddress.ip_address(host))
            is_ip_literal = True
        except ValueError:
            pass
    if host and not is_ip_literal:
        # Internationalized names normalize to punycode so a real
        # public link is not reported malformed for its script.
        try:
            host = host.encode("idna").decode("ascii")
        except (UnicodeError, ValueError):
            result["malformed_reason"] = "invalid host name"
            return result
    if not host or (not is_ip_literal and not _HOST_RE.match(host)):
        result["malformed_reason"] = "invalid host name"
        return result
    if host.startswith("www."):
        host = host[4:]
    path = parsed.path or "/"
    if len(path) > 1:
        path = path.rstrip("/") or "/"
    query_pairs = [
        (key, value)
        for key, value in parse_qsl(parsed.query, keep_blank_values=True)
        if key.lower() not in _TRACKING_PARAMS
    ]
    query = urlencode(sorted(query_pairs))
    authority = f"[{host}]" if ":" in host else host
    if port and not (
        (scheme == "https" and port == 443)
        or (scheme == "http" and port == 80)
    ):
        authority = f"{authority}:{port}"
    normalized = f"{scheme}://{authority}{path}"
    if query:
        normalized += "?" + query
    result.update({
        "valid": True,
        "normalized": normalized,
        "domain": host,
        "scheme": scheme,
    })
    return result


def analyze_links(
    items: Iterable[Any],
) -> Dict[str, Any]:
    """Structured summary of publicly displayed links.

    ``items`` may contain URL strings, ``{"url": ..., "source":
    ...}`` mappings (as produced by ``extract.extract_links`` plus
    a source label), or ``(url, source)`` pairs. Links are only
    parsed and categorized by rule; they are never visited.
    """
    links: List[Dict[str, Any]] = []
    malformed: List[Dict[str, Any]] = []
    by_normalized: Dict[str, Dict[str, Any]] = {}
    by_category: Dict[str, int] = {}
    total = 0
    truncated = False
    for item in items:
        if total >= MAX_LINK_ITEMS:
            # One extra item proves the input was longer than the
            # bound; the summary says so instead of silently
            # presenting the first items as the whole list.
            truncated = True
            break
        total += 1
        if isinstance(item, Mapping):
            raw = item.get("url", "")
            source = str(item.get("source") or "public text")
        elif isinstance(item, (tuple, list)) and len(item) == 2:
            raw, source = item[0], str(item[1])
        else:
            raw, source = item, "public text"
        source = "".join(
            ch for ch in source if ord(ch) >= 0x20 and ord(ch) != 0x7F
        ).strip()[:60] or "public text"
        info = normalize_url(raw)
        if not info["valid"]:
            original = raw if isinstance(raw, str) else ""
            # Reports are read in terminals and spreadsheets:
            # control characters never reach an export, and a
            # hostile oversized value cannot bloat the report.
            original = "".join(
                ch for ch in original
                if ord(ch) >= 0x20 and ord(ch) != 0x7F
            )[:500]
            # A malformed link may carry embedded credentials;
            # the secret itself never reaches a screen or report.
            original = re.sub(
                r"(://)[^/@\s]*@", r"\1***@", original
            )
            malformed.append({
                "original": original,
                "source": source,
                "reason": info["malformed_reason"],
            })
            continue
        category, rule = categorize_domain(info["domain"])
        entry = by_normalized.get(info["normalized"])
        if entry is None:
            entry = {
                "normalized": info["normalized"],
                "domain": info["domain"],
                "scheme": info["scheme"],
                "category": category,
                "rule": rule,
                "sources": [],
                "occurrences": 0,
            }
            by_normalized[info["normalized"]] = entry
            links.append(entry)
            by_category[category] = by_category.get(category, 0) + 1
        entry["occurrences"] += 1
        if source not in entry["sources"]:
            entry["sources"].append(source)
    duplicates = [
        {
            "normalized": entry["normalized"],
            "occurrences": entry["occurrences"],
            "sources": list(entry["sources"]),
        }
        for entry in links
        if entry["occurrences"] > 1
    ]
    return {
        "total": total,
        "truncated": truncated,
        "limit": MAX_LINK_ITEMS,
        "unique": len(links),
        "duplicate_count": sum(d["occurrences"] - 1 for d in duplicates),
        "duplicates": duplicates,
        "malformed": malformed,
        "malformed_count": len(malformed),
        "by_category": dict(sorted(by_category.items())),
        "links": links,
        "note": "Links are parsed and categorized by rule only; "
                "they are never visited.",
    }


def metadata_completeness(
    fields: Mapping[str, Mapping[str, Any]],
) -> Dict[str, Any]:
    """Availability counts over a ``profile_fields()`` mapping.

    ``percent_available`` is available fields divided by all
    tracked fields; empty, restricted and unavailable fields are
    reported separately and never counted as collected.
    """
    counts = {"available": 0, "empty": 0, "restricted": 0, "unavailable": 0}
    for meta in fields.values():
        if not isinstance(meta, Mapping):
            counts["unavailable"] += 1
            continue
        availability = str(meta.get("availability") or "unavailable")
        if availability not in counts:
            availability = "unavailable"
        counts[availability] += 1
    total = sum(counts.values())
    percent = round(counts["available"] * 100.0 / total, 1) if total else 0.0
    return {
        "total_fields": total,
        "available": counts["available"],
        "empty": counts["empty"],
        "restricted": counts["restricted"],
        "unavailable": counts["unavailable"],
        "percent_available": percent,
        "rule": "percent_available = available / total tracked fields",
    }


def consistency_warnings(
    profile: Mapping[str, Any],
    bio_analysis: Optional[Mapping[str, Any]] = None,
) -> List[Dict[str, str]]:
    """Observation-only consistency notes over collected public data.

    Each warning states what was observed and the rule behind it;
    none of them is a conclusion about the account owner.
    """
    warnings: List[Dict[str, str]] = []

    def add(code: str, observation: str, rule: str) -> None:
        warnings.append(
            {"code": code, "observation": observation, "rule": rule}
        )

    unavailable = profile.get("unavailable_fields") or {}
    if not isinstance(unavailable, Mapping):
        unavailable = {}
    followers = profile.get("followers")
    following = profile.get("following")
    if (
        isinstance(followers, int)
        and not isinstance(followers, bool)
        and isinstance(following, int)
        and not isinstance(following, bool)
        and followers > 0
        and following > 0
    ):
        # Integer comparisons first: corrupt huge counts cannot
        # overflow float division, and Decimal formats any ratio
        # in bounded space.
        with localcontext() as context:
            context.prec = 12
            ratio = Decimal(followers) / Decimal(following)
        if followers >= 100 * following:
            add(
                "ratio_high",
                f"follower/following ratio is {ratio:.1f}"
                if ratio < 10 ** 15
                else f"follower/following ratio is {ratio:.3g}",
                "observation: ratio >= 100",
            )
        elif followers * 100 <= following:
            add(
                "ratio_low",
                f"follower/following ratio is {ratio:.3f}"
                if ratio >= Decimal("0.000001")
                else f"follower/following ratio is {ratio:.3g}",
                "observation: ratio <= 0.01",
            )
    if profile.get("username") and profile.get("userid") is None \
            and "userid" not in unavailable:
        add(
            "userid_missing",
            "username collected but no user id was published",
            "observation: userid empty while username present",
        )
    external = str(profile.get("external_url") or "")
    if external and bio_analysis is not None:
        links = bio_analysis.get("links") or []
        domains = {
            str(link.get("domain") or "")
            for link in links if isinstance(link, Mapping)
        }
        info = normalize_url(external)
        if info["valid"] and info["domain"] not in domains:
            add(
                "external_link_not_in_bio_links",
                "external link domain is absent from bio link list",
                "observation: external_url domain not in extracted links",
            )
    if unavailable:
        add(
            "fields_unavailable",
            f"{len(unavailable)} field(s) could not be collected: "
            + ", ".join(sorted(str(k) for k in unavailable)),
            "observation: unavailable_fields is not empty",
        )
    return warnings


def _normalize_text(value: Any) -> str:
    text = value if isinstance(value, str) else ""
    return " ".join(text.casefold().split())


def compare_text(first: Any, second: Any) -> Dict[str, Any]:
    """Classify two public text values: exact/similar/different/missing.

    Exact means identical after case/whitespace normalization.
    Similar means a difflib sequence ratio at or above
    ``SIMILARITY_THRESHOLD`` (0.85). Missing means at least one
    side has no text, so no similarity claim is made.
    """
    a, b = _normalize_text(first), _normalize_text(second)
    if not a or not b:
        return {
            "status": "missing",
            "similarity": None,
            "method": "normalized text comparison",
            "threshold": SIMILARITY_THRESHOLD,
            "truncated": False,
        }
    if a == b:
        # Equality is checked on the full normalized text, so a
        # difference past the similarity bound is never "exact".
        return {
            "status": "exact",
            "similarity": 1.0,
            "method": "identical after case/whitespace normalization",
            "threshold": SIMILARITY_THRESHOLD,
            "truncated": False,
        }
    truncated = (
        len(a) > MAX_TEXT_COMPARE_CHARS
        or len(b) > MAX_TEXT_COMPARE_CHARS
    )
    ratio = round(
        difflib.SequenceMatcher(
            None,
            a[:MAX_TEXT_COMPARE_CHARS],
            b[:MAX_TEXT_COMPARE_CHARS],
        ).ratio(),
        4,
    )
    return {
        "status": "similar" if ratio >= SIMILARITY_THRESHOLD else "different",
        "similarity": ratio,
        "method": (
            "difflib sequence ratio on the first "
            f"{MAX_TEXT_COMPARE_CHARS} normalized characters"
            if truncated
            else "difflib sequence ratio on normalized text"
        ),
        "threshold": SIMILARITY_THRESHOLD,
        "truncated": truncated,
    }
