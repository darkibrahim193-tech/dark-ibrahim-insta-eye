# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Profile intelligence: safe field access, analysis, image metadata.

Profile objects come from Instaloader. Many attributes are Python
properties that can raise (for example ``LoginRequiredException``
for ``external_url`` when Instagram requires authentication), and a
plain ``getattr`` default does NOT protect against that. Every field
is therefore read through :func:`safe_attr`, which isolates each
failure, records the reason category in ``unavailable_fields`` and
lets the remaining public fields through. Image dimensions are
parsed with the standard library only.
"""

from __future__ import annotations

import errno
import hashlib
import ipaddress
import logging
import os
import shutil
import socket
import struct
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Optional
from urllib.parse import urljoin, urlparse

from .analysis import (
    SIMILARITY_NOTE,
    compare_text,
    consistency_warnings,
    metadata_completeness,
)
from .errors import map_error
from .extract import analyze_bio
from .storage import (
    inspect_jpeg_structure,
    inspect_png_structure,
    safe_filename,
    sha256_file,
    unique_path,
)

BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)
MAX_IMAGE_BYTES = 20 * 1024 * 1024  # 20 MB
IMAGE_CONTENT_TYPES = ("image/jpeg", "image/png", "image/webp", "image/gif")

logger = logging.getLogger("insta_eye.profile")

# (output field, Instaloader attribute)
_PROFILE_FIELDS = (
    ("username", "username"),
    ("full_name", "full_name"),
    ("userid", "userid"),
    ("biography", "biography"),
    ("external_url", "external_url"),
    ("followers", "followers"),
    ("following", "followees"),
    ("posts", "mediacount"),
    ("is_private", "is_private"),
    ("is_verified", "is_verified"),
    ("is_business_account", "is_business_account"),
    ("profile_pic_url", "profile_pic_url"),
)


def safe_attr(obj: Any, attr: str, default: Any = None):
    """Read one attribute/property without ever raising.

    Returns ``(value, None)`` on success and ``(default, category)``
    when the access raises, where category is the mapped error
    category (``login_required``, ``rate_limited``, ``timeout`` ...)
    or ``unavailable``. The failure is logged by category only, so
    no profile data or secret can leak into logs.
    """
    try:
        return getattr(obj, attr), None
    except AttributeError:
        logger.debug("profile field %s is absent", attr)
        return default, "unavailable"
    except Exception as exc:  # noqa: BLE001 - isolated per field
        category, _ = map_error(exc)
        if category == "error":
            category = "unavailable"
        logger.warning("profile field %s unavailable (%s)", attr, category)
        return default, category


def fmt_num(value: Any) -> str:
    """Format a count safely; Instagram sometimes returns None."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return "N/A"
    return f"{value:,}"


def _safe_int(
    value: Any, maximum: Optional[int] = None
) -> Optional[int]:
    """Non-negative count/id, or None for anything else.

    Followers/following/posts/userid can never be negative; a
    negative server value is corrupt data, shown as unavailable
    rather than as a real count. Counts also carry a generous
    upper bound: a value past it is corrupt data, and accepting
    it would overflow ratio arithmetic downstream.
    """
    if isinstance(value, bool):
        return None
    number: Optional[int] = None
    if isinstance(value, int):
        number = value
    elif isinstance(value, float) and value.is_integer():
        number = int(value)
    if number is None or number < 0:
        return None
    if maximum is not None and number > maximum:
        return None
    return number


# Generous ceilings for public counts (the largest real accounts
# are orders of magnitude below these) and for user ids.
MAX_PROFILE_COUNT = 999_999_999_999
MAX_USER_ID = 999_999_999_999_999_999


def _safe_bool(value: Any) -> bool:
    """True only for real truthy flags, never for the string "false"."""
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in ("true", "yes", "1")
    return value == 1


def profile_to_dict(profile: Any) -> Dict[str, Any]:
    """Convert an Instaloader profile (or mapping) to a plain dict.

    Existing keys/types are unchanged. Fields whose property raised
    (restricted or unavailable metadata) fall back to empty/None and
    are listed in ``unavailable_fields`` as ``{field: category}`` so
    callers can show an explicit restricted status. One failing
    optional field never loses the fields that did load.
    """
    unavailable: Dict[str, str] = {}
    if isinstance(profile, dict):
        data = dict(profile)
        raw_unavailable = data.pop("unavailable_fields", None)
        if isinstance(raw_unavailable, dict):
            unavailable = {
                str(k): str(v) for k, v in raw_unavailable.items()
            }
    else:
        data = {}
        for field, attr in _PROFILE_FIELDS:
            value, category = safe_attr(profile, attr)
            data[field] = value
            if category is not None:
                unavailable[field] = category
    def _text(value: Any) -> str:
        # Bound untrusted text (real bios/names/URLs are far
        # shorter) so a corrupt or hostile payload cannot bloat
        # memory, reports and snapshots on a low-memory phone.
        if isinstance(value, str):
            return value[:10000]
        if value is None:
            return ""
        if isinstance(value, (bytes, bytearray)):
            return bytes(value[:40000]).decode(
                "utf-8", errors="replace"
            )[:10000]
        try:
            return str(value)[:10000]
        except Exception:  # noqa: BLE001 - hostile/broken __str__
            logger.warning("profile text field could not be rendered")
            return ""

    return {
        "username": _text(data.get("username")),
        "full_name": _text(data.get("full_name")),
        "userid": _safe_int(data.get("userid"), MAX_USER_ID),
        "biography": _text(data.get("biography")),
        "external_url": _text(data.get("external_url")),
        "followers": _safe_int(data.get("followers"), MAX_PROFILE_COUNT),
        "following": _safe_int(data.get("following"), MAX_PROFILE_COUNT),
        "posts": _safe_int(data.get("posts"), MAX_PROFILE_COUNT),
        "is_private": _safe_bool(data.get("is_private")),
        "is_verified": _safe_bool(data.get("is_verified")),
        "is_business_account": _safe_bool(data.get("is_business_account")),
        "profile_pic_url": _text(data.get("profile_pic_url")),
        "unavailable_fields": unavailable,
    }


# unavailable_fields categories that mean access was restricted,
# as opposed to the field simply being absent/unreadable.
_RESTRICTED_CATEGORIES = frozenset(
    {"login_required", "private", "forbidden", "checkpoint",
     "session_expired"}
)


def profile_fields(
    profile: Any,
    collected_at: Optional[str] = None,
    source: str = "instagram_public_profile",
) -> Dict[str, Dict[str, Any]]:
    """Per-field metadata view of a profile (additive data model).

    Returns ``{field: {name, value, availability, source,
    collected_at, explanation}}`` where availability is one of
    ``available`` (a real value, including ``False``/``0``),
    ``empty`` (loaded fine, nothing there), ``restricted`` (login
    or permission needed) or ``unavailable`` (could not be read).
    Values come from :func:`profile_to_dict`, whose keys/types are
    unchanged; nothing is invented for missing fields.
    """
    data = profile_to_dict(profile)
    # "" means the caller does not know when the data was
    # collected (e.g. comparing stored records): report unknown
    # instead of fabricating a fresh timestamp.
    stamp = (
        None if collected_at == ""
        else collected_at or datetime.now(timezone.utc).isoformat()
    )
    unavailable = data.get("unavailable_fields") or {}
    fields: Dict[str, Dict[str, Any]] = {}
    for field, _attr in _PROFILE_FIELDS:
        value = data.get(field)
        category = unavailable.get(field)
        if category in _RESTRICTED_CATEGORIES:
            availability = "restricted"
            explanation = f"restricted ({category})"
        elif category is not None:
            availability = "unavailable"
            explanation = f"unavailable ({category})"
        elif value is None or value == "":
            availability = "empty"
            explanation = "loaded; no value published"
        else:
            availability = "available"
            explanation = ""
        fields[field] = {
            "name": field,
            "value": value,
            "availability": availability,
            "source": source,
            "collected_at": stamp,
            "explanation": explanation,
        }
    return fields


def analyze_profile(profile: Any) -> Dict[str, Any]:
    """Full public profile analysis summary."""
    data = profile_to_dict(profile)
    followers = data["followers"]
    following = data["following"]
    # An unavailable count is unknown, never zero: no ratio is
    # claimed unless both counts were really collected and the
    # following count is non-zero.
    ratio = (
        round(followers / following, 3)
        if followers is not None and following
        else None
    )
    unavailable = data["unavailable_fields"]
    bio_analysis = analyze_bio(data["biography"], data["external_url"])
    fields = profile_fields(
        data,
        collected_at=datetime.now(timezone.utc).isoformat(),
    )
    return {
        "profile": data,
        "account_type": (
            "unknown"
            if "is_private" in unavailable
            else ("private" if data["is_private"] else "public")
        ),
        # Unavailable flags are unknown (None), never False.
        "verified": (
            None if "is_verified" in unavailable
            else data["is_verified"]
        ),
        "business": (
            None if "is_business_account" in unavailable
            else data["is_business_account"]
        ),
        "follower_following_ratio": ratio,
        "bio_analysis": bio_analysis,
        "fields": fields,
        "metadata_completeness": metadata_completeness(fields),
        "consistency_warnings": consistency_warnings(data, bio_analysis),
    }


def compare_profiles(
    first: Any,
    second: Any,
    first_collected_at: Optional[str] = None,
    second_collected_at: Optional[str] = None,
) -> Dict[str, Any]:
    """Side-by-side comparison of two profiles (fetched or snapshots).

    The original ``comparison``/``deltas_second_minus_first`` keys
    are unchanged. Added keys classify text fields as exact /
    similar / different / missing (see ``analysis.compare_text``),
    report per-field availability on both sides, and carry the
    collection timestamps when the caller knows them. Similarity
    of public fields never proves the accounts share an owner.
    """
    a, b = profile_to_dict(first), profile_to_dict(second)
    fields = (
        "username", "full_name", "followers", "following", "posts",
        "is_private", "is_verified", "is_business_account",
    )

    def shown(data: Dict[str, Any], field: str) -> Any:
        # A field that could not be collected is None here, never
        # a fabricated False/empty value.
        if field in data["unavailable_fields"]:
            return None
        return data.get(field)

    rows = {
        field: {"first": shown(a, field), "second": shown(b, field)}
        for field in fields
    }
    deltas = {}
    for field in ("followers", "following", "posts"):
        if isinstance(a.get(field), int) and isinstance(b.get(field), int):
            deltas[field] = b[field] - a[field]
    text_fields = ("username", "full_name", "biography", "external_url")
    text_comparison = {
        field: compare_text(a.get(field), b.get(field))
        for field in text_fields
    }
    fields_a = profile_fields(
        a, collected_at=first_collected_at or ""
    )
    fields_b = profile_fields(
        b, collected_at=second_collected_at or ""
    )
    availability = {
        field: {
            "first": fields_a[field]["availability"],
            "second": fields_b[field]["availability"],
        }
        for field in fields_a
    }
    same_account = bool(
        (a["username"] and b["username"]
         and a["username"].casefold() == b["username"].casefold())
        or (a["userid"] is not None and a["userid"] == b["userid"])
    )
    return {
        "comparison": rows,
        "same_account": same_account,
        "unavailable_fields": {
            "first": dict(a["unavailable_fields"]),
            "second": dict(b["unavailable_fields"]),
        },
        "deltas_second_minus_first": deltas,
        "text_comparison": text_comparison,
        "availability": availability,
        "collected_at": {
            "first": first_collected_at,
            "second": second_collected_at,
        },
        "similarity_note": SIMILARITY_NOTE,
    }


def image_dimensions(data: bytes) -> Dict[str, Any]:
    """Parse format and dimensions of PNG/JPEG/GIF bytes (stdlib only)."""
    if data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) >= 24:
        width, height = struct.unpack(">II", data[16:24])
        return {"format": "png", "width": width, "height": height}
    if data[:6] in (b"GIF87a", b"GIF89a") and len(data) >= 10:
        width, height = struct.unpack("<HH", data[6:10])
        return {"format": "gif", "width": width, "height": height}
    if data.startswith(b"\xff\xd8"):
        index = 2
        while index + 9 < len(data):
            if data[index] != 0xFF:
                index += 1
                continue
            marker = data[index + 1]
            if marker == 0xFF:
                index += 1  # fill byte before the real marker
                continue
            if marker in (0xC0, 0xC1, 0xC2):
                height, width = struct.unpack(">HH", data[index + 5:index + 9])
                return {"format": "jpeg", "width": width, "height": height}
            if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
                index += 2
                continue
            segment_length = struct.unpack(">H", data[index + 2:index + 4])[0]
            index += 2 + segment_length
        return {"format": "jpeg", "width": None, "height": None}
    if len(data) >= 30 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        chunk = data[12:16]
        if chunk == b"VP8X":
            width = int.from_bytes(data[24:27], "little") + 1
            height = int.from_bytes(data[27:30], "little") + 1
            return {"format": "webp", "width": width, "height": height}
        if chunk == b"VP8L" and len(data) >= 25:
            bits = int.from_bytes(data[21:25], "little")
            return {
                "format": "webp",
                "width": (bits & 0x3FFF) + 1,
                "height": ((bits >> 14) & 0x3FFF) + 1,
            }
        if chunk == b"VP8 " and len(data) >= 30:
            width = struct.unpack("<H", data[26:28])[0] & 0x3FFF
            height = struct.unpack("<H", data[28:30])[0] & 0x3FFF
            return {"format": "webp", "width": width, "height": height}
        return {"format": "webp", "width": None, "height": None}
    return {"format": "unknown", "width": None, "height": None}


def image_metadata(
    data: bytes, content_type: str = ""
) -> Dict[str, Any]:
    """Metadata for a downloaded public profile image."""
    meta = image_dimensions(data)
    meta["size_bytes"] = len(data)
    meta["size_kb"] = round(len(data) / 1024, 1)
    meta["content_type"] = content_type or f"image/{meta['format']}"
    return meta


def inspect_image_file(path: Path, head: bytes, total: int) -> Dict[str, Any]:
    """Format/dimensions/completeness of a downloaded image file.

    The head parse identifies the format; the file walk proves the
    image is not truncated (PNG IEND / JPEG EOI / GIF trailer /
    WebP RIFF size) without loading it into memory.
    """
    meta = image_dimensions(head)
    fmt = meta["format"]
    complete = False
    try:
        with open(path, "rb") as handle:
            if fmt == "png":
                complete = inspect_png_structure(handle, total)
            elif fmt == "jpeg":
                width, height, complete = inspect_jpeg_structure(
                    handle, total
                )
                if width and height:
                    meta["width"], meta["height"] = width, height
            elif fmt == "gif":
                handle.seek(max(0, total - 16))
                complete = handle.read().rstrip(b"\r\n\t ") \
                    .endswith(b"\x3b")
            elif fmt == "webp" and total >= 12:
                handle.seek(4)
                riff_size = struct.unpack("<I", handle.read(4))[0]
                complete = 0 < riff_size + 8 <= total
    except OSError:
        complete = False
    meta["complete"] = complete
    return meta


_LOCAL_HOSTNAMES = frozenset({"localhost"})


def _is_public_ip(value: str) -> bool:
    """True only for a globally routable IP literal.

    IPv6 transition forms are unwrapped first: an IPv4-mapped,
    6to4, Teredo or well-known NAT64 address is public only when
    the IPv4 address it embeds is public, so an embedded private
    address cannot hide inside a globally-scoped IPv6 literal.
    """
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        return False
    if isinstance(address, ipaddress.IPv6Address):
        embedded = address.ipv4_mapped or address.sixtofour
        if embedded is None and address.teredo is not None:
            embedded = address.teredo[1]
        if embedded is None and address in ipaddress.ip_network(
            "64:ff9b::/96"
        ):
            embedded = ipaddress.IPv4Address(int(address) & 0xFFFFFFFF)
        if embedded is not None:
            return bool(embedded.is_global)
    return bool(address.is_global)


def _assert_public_hostname(host: str) -> None:
    """Refuse local/internal hostnames and non-public IP literals."""
    cleaned = str(host or "").rstrip(".").lower()
    if not cleaned:
        raise ValueError("image URL host is not a public host")
    if cleaned in _LOCAL_HOSTNAMES or cleaned.endswith(".localhost") or \
            cleaned.endswith(".local") or cleaned.endswith(".internal"):
        raise ValueError("image URL host is not a public host")
    try:
        ipaddress.ip_address(cleaned)
    except ValueError:
        return
    if not _is_public_ip(cleaned):
        raise ValueError("image URL host is not a public address")


def validate_image_url(url: str) -> str:
    """Validate a public image URL before any request is made.

    HTTPS only, port 443 only, no embedded credentials, and the
    host must not be localhost or a private/loopback/link-local/
    reserved/multicast IP literal — an untrusted profile-picture
    URL must never reach internal services (SSRF). Hostnames are
    additionally resolved and checked at download time; see
    :func:`_assert_public_host`.
    """
    parsed = urlparse(str(url or "").strip())
    if parsed.scheme != "https":
        raise ValueError("image URL must use https")
    host = (parsed.hostname or "").rstrip(".").lower()
    if not host:
        raise ValueError("image URL has no host")
    if parsed.username or parsed.password:
        raise ValueError("image URL must not contain credentials")
    try:
        port = parsed.port
    except ValueError:
        raise ValueError("image URL has an invalid port") from None
    if port not in (None, 443):
        raise ValueError("image URL must use port 443")
    _assert_public_hostname(host)
    return parsed.geturl()


def _assert_public_host(
    url: str,
    resolver: Callable[..., Any] = socket.getaddrinfo,
) -> None:
    """Resolve ``url``'s host and refuse non-public addresses.

    Called immediately before every request hop (initial URL and
    each redirect), so a hostname that flips to a private answer
    between hops is caught at the next hop. Every returned
    address must be public: a mixed public+private answer is
    refused outright, as is a canonical (CNAME) name pointing at
    a local/internal host or a non-public literal. Resolution
    failure, an empty answer or a malformed answer fails closed
    with a connection error instead of letting the HTTP layer
    resolve the name again unchecked.
    """
    host = (urlparse(url).hostname or "").rstrip(".").lower()
    _assert_public_hostname(host)
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        return  # literal already validated by validate_image_url
    try:
        infos = resolver(
            host,
            443,
            type=socket.SOCK_STREAM,
            proto=socket.IPPROTO_TCP,
            flags=getattr(socket, "AI_CANONNAME", 0),
        )
    except (OSError, UnicodeError, TypeError, ValueError):
        raise ConnectionError(
            "image host could not be resolved safely"
        ) from None
    addresses = []
    for info in infos or []:
        try:
            canonical = str(info[3] or "") if len(info) > 3 else ""
            sockaddr = info[4] if len(info) > 4 else None
        except (TypeError, IndexError):
            continue
        if canonical:
            _assert_public_hostname(canonical)
        if not sockaddr:
            continue
        # Strip IPv6 zone ids before classifying.
        address = str(sockaddr[0]).split("%", 1)[0]
        if address:
            addresses.append(address)
    if not addresses:
        raise ConnectionError("image host could not be resolved safely")
    if any(not _is_public_ip(address) for address in addresses):
        raise ValueError(
            "image URL host resolves to a non-public address"
        )


def _is_transient(exc: BaseException) -> bool:
    """True for failures worth one retry (never for 429 rate limits)."""
    name = type(exc).__name__
    if name in ("ConnectTimeout", "ReadTimeout", "Timeout", "ConnectionError"):
        return True
    status = getattr(getattr(exc, "response", None), "status_code", None)
    return isinstance(status, int) and status >= 500


def retry_after_seconds(exc: BaseException, cap: float = 30.0) -> Optional[float]:
    """Server-provided ``Retry-After`` delay in seconds, capped.

    Accepts the delta-seconds and HTTP-date forms. Returns ``None``
    when the header is absent or unparseable. The cap keeps a
    hostile or broken header from parking the tool for hours.
    """
    headers = getattr(getattr(exc, "response", None), "headers", None)
    if not headers:
        return None
    try:
        raw = headers.get("Retry-After") or headers.get("retry-after")
    except Exception:  # noqa: BLE001 - header object is untrusted
        return None
    if raw is None:
        return None
    text = str(raw).strip()
    try:
        return max(0.0, min(float(text), cap))
    except ValueError:
        pass
    try:
        from email.utils import parsedate_to_datetime

        when = parsedate_to_datetime(text)
        if when is None:
            return None
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        delay = (when - datetime.now(timezone.utc)).total_seconds()
    except (TypeError, ValueError, OverflowError):
        return None
    return max(0.0, min(delay, cap))


def download_image(
    url: str,
    destination: Path,
    session: Any = None,
    timeout: int = 30,
    max_bytes: int = MAX_IMAGE_BYTES,
    retries: int = 2,
    sleep_fn: Callable[[float], None] = time.sleep,
    progress_fn: Optional[Callable[[int, Optional[int]], None]] = None,
    resolver: Optional[Callable[..., Any]] = None,
) -> Dict[str, Any]:
    """Stream-download an image with size cap and content validation.

    HTTPS only; the downloaded bytes must really be a JPEG/PNG/WebP/GIF
    image (magic bytes), not just claim an image content type. Writes
    atomically and returns image metadata. Transient network/5xx
    failures are retried with bounded backoff that honours a
    server ``Retry-After`` header (capped at 30s); 429 rate limits
    and other 4xx responses are never retried automatically, so
    the tool cannot create a request storm. ``retries`` is the
    number of extra attempts (0 disables retrying). ``session``
    is any object with a requests-compatible ``get`` (injectable
    for tests).
    """
    url = validate_image_url(url)
    if session is None:
        import requests

        session = requests
        if resolver is None:
            resolver = socket.getaddrinfo
    try:
        extra = max(0, min(int(retries), 5))
    except (TypeError, ValueError, OverflowError):
        extra = 0
    attempt = 0
    while True:
        attempt += 1
        try:
            return _download_image_once(
                url, Path(destination), session, timeout, max_bytes,
                progress_fn, resolver,
            )
        except Exception as exc:  # noqa: BLE001 - classified for retry
            if attempt > extra or not _is_transient(exc):
                raise
            delay = retry_after_seconds(exc)
            if delay is None:
                delay = min(2 ** attempt, 8)
            logger.warning(
                "image download attempt %d failed (%s); retrying in %.0fs",
                attempt, type(exc).__name__, delay,
            )
            sleep_fn(delay)


_FORMAT_EXTENSIONS = {
    "jpeg": ".jpg", "png": ".png", "webp": ".webp", "gif": ".gif",
}


def _download_image_once(
    url: str,
    destination: Path,
    session: Any,
    timeout: int,
    max_bytes: int,
    progress_fn: Optional[Callable[[int, Optional[int]], None]] = None,
    resolver: Optional[Callable[..., Any]] = None,
) -> Dict[str, Any]:
    """One streaming attempt: temp file, hash, verify, atomic rename.

    Bytes are streamed to a temporary file in the destination
    directory (never held whole in memory), hashed as they arrive,
    and only renamed into place after the size, signature and
    dimension checks pass. An existing file is never overwritten:
    identical content is reported as a duplicate, different
    content gets a numbered name, and the extension is corrected
    to the real image format. Any failure removes the temp file.
    """
    destination = Path(destination)
    parent = destination.parent.expanduser().resolve()
    parent.mkdir(parents=True, exist_ok=True)
    stem = Path(safe_filename(destination.name, "profile_pic")).stem
    # Redirects are followed manually (max 5) so every hop is
    # re-validated: a public URL must not redirect the tool to a
    # private/internal address or downgrade to plain HTTP.
    current_url = url
    response = None
    for _hop in range(6):
        if resolver is not None:
            _assert_public_host(current_url, resolver)
        response = session.get(
            current_url,
            headers={"User-Agent": BROWSER_UA},
            timeout=(min(10, timeout), timeout),
            stream=True,
            allow_redirects=False,
        )
        status = getattr(response, "status_code", 200)
        if status not in (301, 302, 303, 307, 308):
            break
        headers = getattr(response, "headers", {}) or {}
        location = headers.get("Location") or headers.get("location")
        close = getattr(response, "close", None)
        if callable(close):
            close()
        if not location:
            raise ValueError("download redirect without a target")
        current_url = validate_image_url(urljoin(current_url, str(location)))
    else:
        raise ValueError("too many download redirects")
    tmp_name = ""
    try:
        response.raise_for_status()
        headers = getattr(response, "headers", {}) or {}
        content_type = str(headers.get("Content-Type", "")).split(";")[0].strip().lower()
        if content_type and content_type not in IMAGE_CONTENT_TYPES:
            raise ValueError(
                f"unsupported media content type: {content_type}"
            )
        declared: Optional[int] = None
        raw_declared = headers.get("Content-Length")
        try:
            if raw_declared is not None:
                declared = int(raw_declared)
        except (TypeError, ValueError):
            declared = None
        if declared is not None and declared <= 0:
            declared = None  # invalid header; trust the stream
        encoding = str(
            headers.get("Content-Encoding", "") or ""
        ).strip().lower()
        if encoding and encoding != "identity":
            # Content-Length counts encoded bytes while the stream
            # yields decoded bytes; the two cannot be compared.
            # Completeness is proven by the image structure check.
            declared = None
        if declared is not None and declared > max_bytes:
            raise ValueError(
                f"image exceeds the {max_bytes // (1024 * 1024)} MB size cap"
            )
        if declared:
            try:
                free = shutil.disk_usage(parent).free
            except OSError:
                free = None
            if free is not None and free < declared:
                raise OSError(
                    errno.ENOSPC,
                    "not enough storage space for this download",
                )
        fd, tmp_name = tempfile.mkstemp(
            dir=str(parent), prefix=".insta-eye-", suffix=".tmp"
        )
        digest = hashlib.sha256()
        head = bytearray()
        total = 0
        with os.fdopen(fd, "wb") as handle:
            for chunk in response.iter_content(chunk_size=65536):
                if not chunk:
                    continue
                if not isinstance(chunk, (bytes, bytearray)):
                    raise ValueError("download returned non-binary data")
                total += len(chunk)
                if total > max_bytes:
                    raise ValueError(
                        f"image exceeds the "
                        f"{max_bytes // (1024 * 1024)} MB size cap"
                    )
                if len(head) < 65536:
                    head.extend(chunk[: 65536 - len(head)])
                digest.update(chunk)
                handle.write(chunk)
                if progress_fn is not None:
                    progress_fn(total, declared)
            handle.flush()
            os.fsync(handle.fileno())
    except BaseException:
        if tmp_name:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
        raise
    finally:
        close = getattr(response, "close", None)
        if callable(close):
            close()
    try:
        if total == 0:
            raise ValueError("downloaded image is empty")
        if declared is not None and total != declared:
            raise ValueError(
                f"incomplete download: received {total} of "
                f"{declared} bytes"
            )
        meta = inspect_image_file(Path(tmp_name), bytes(head), total)
        meta["size_bytes"] = total
        meta["size_kb"] = round(total / 1024, 1)
        meta["content_type"] = f"image/{meta['format']}"
        if meta["format"] not in _FORMAT_EXTENSIONS:
            raise ValueError("downloaded file is not a valid image")
        if not meta["width"] or not meta["height"]:
            raise ValueError("downloaded image has invalid dimensions")
        if not meta.pop("complete", False):
            raise ValueError(
                "incomplete download: image data is truncated"
            )
        sha256 = digest.hexdigest()
        extension = _FORMAT_EXTENSIONS[meta["format"]]
        wanted = parent / (stem + extension)
        # Duplicate prevention: identical bytes already saved in
        # this folder (wanted name, numbered variant, or any other
        # image name) are reported, not saved as a second copy.
        # The scan is bounded and only same-size regular files are
        # hashed; symlinks are never followed.
        ordered = [wanted] + [
            parent / f"{stem}_{i}{extension}" for i in range(1, 100)
        ]
        seen = {str(candidate) for candidate in ordered}
        try:
            siblings = sorted(parent.iterdir())[:1000]
        except OSError:
            siblings = []
        for sibling in siblings:
            if str(sibling) not in seen and sibling.suffix.lower() \
                    in (".jpg", ".jpeg", ".png", ".webp", ".gif"):
                ordered.append(sibling)
        hashed = 0
        for candidate in ordered:
            if hashed >= 100:
                break
            if not candidate.is_file() or candidate.is_symlink():
                continue
            try:
                if candidate.stat().st_size != total:
                    continue
                hashed += 1
                if sha256_file(candidate) == sha256:
                    os.unlink(tmp_name)
                    tmp_name = ""
                    meta.update({
                        "size_bytes": total,
                        "size_kb": round(total / 1024, 1),
                        "sha256": sha256,
                        "path": str(candidate),
                        "duplicate": True,
                        "integrity_verified": True,
                    })
                    return meta
            except OSError:
                continue
        final = unique_path(wanted)
        os.replace(tmp_name, final)
        tmp_name = ""
        meta.update({
            "size_bytes": total,
            "size_kb": round(total / 1024, 1),
            "sha256": sha256,
            "path": str(final),
            "duplicate": False,
            "integrity_verified": True,
            "extension_corrected": final.suffix != destination.suffix,
        })
        return meta
    except BaseException:
        if tmp_name:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
        raise
