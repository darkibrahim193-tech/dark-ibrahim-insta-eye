"""Profile intelligence: safe field access, analysis, image metadata.

Profile objects come from Instaloader; every field is read with
``getattr`` defaults so missing/None values never crash the tool.
Image dimensions are parsed with the standard library only.
"""

from __future__ import annotations

import struct
from pathlib import Path
from typing import Any, Dict, Optional

from .extract import analyze_bio
from .storage import atomic_write_bytes

BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)
MAX_IMAGE_BYTES = 20 * 1024 * 1024  # 20 MB
IMAGE_CONTENT_TYPES = ("image/jpeg", "image/png", "image/webp", "image/gif")


def fmt_num(value: Any) -> str:
    """Format a count safely; Instagram sometimes returns None."""
    if isinstance(value, bool) or not isinstance(value, int):
        return "N/A"
    return f"{value:,}"


def _safe_int(value: Any) -> Optional[int]:
    if isinstance(value, bool):
        return None
    return value if isinstance(value, int) else None


def profile_to_dict(profile: Any) -> Dict[str, Any]:
    """Convert an Instaloader profile (or mapping) to a plain dict."""
    if isinstance(profile, dict):
        data = dict(profile)
    else:
        data = {
            "username": getattr(profile, "username", None),
            "full_name": getattr(profile, "full_name", None),
            "userid": getattr(profile, "userid", None),
            "biography": getattr(profile, "biography", None),
            "external_url": getattr(profile, "external_url", None),
            "followers": getattr(profile, "followers", None),
            "following": getattr(profile, "followees", None),
            "posts": getattr(profile, "mediacount", None),
            "is_private": getattr(profile, "is_private", None),
            "is_verified": getattr(profile, "is_verified", None),
            "is_business_account": getattr(profile, "is_business_account", None),
            "profile_pic_url": getattr(profile, "profile_pic_url", None),
        }
    return {
        "username": str(data.get("username") or ""),
        "full_name": data.get("full_name") or "",
        "userid": data.get("userid"),
        "biography": data.get("biography") or "",
        "external_url": data.get("external_url") or "",
        "followers": _safe_int(data.get("followers")),
        "following": _safe_int(data.get("following")),
        "posts": _safe_int(data.get("posts")),
        "is_private": bool(data.get("is_private")),
        "is_verified": bool(data.get("is_verified")),
        "is_business_account": bool(data.get("is_business_account")),
        "profile_pic_url": data.get("profile_pic_url") or "",
    }


def analyze_profile(profile: Any) -> Dict[str, Any]:
    """Full public profile analysis summary."""
    data = profile_to_dict(profile)
    followers = data["followers"] or 0
    following = data["following"] or 0
    ratio = round(followers / following, 3) if following else None
    return {
        "profile": data,
        "account_type": "private" if data["is_private"] else "public",
        "verified": data["is_verified"],
        "business": data["is_business_account"],
        "follower_following_ratio": ratio,
        "bio_analysis": analyze_bio(data["biography"], data["external_url"]),
    }


def compare_profiles(first: Any, second: Any) -> Dict[str, Any]:
    """Side-by-side comparison of two profiles (fetched or snapshots)."""
    a, b = profile_to_dict(first), profile_to_dict(second)
    fields = (
        "username", "full_name", "followers", "following", "posts",
        "is_private", "is_verified", "is_business_account",
    )
    rows = {field: {"first": a.get(field), "second": b.get(field)} for field in fields}
    deltas = {}
    for field in ("followers", "following", "posts"):
        if isinstance(a.get(field), int) and isinstance(b.get(field), int):
            deltas[field] = b[field] - a[field]
    return {"comparison": rows, "deltas_second_minus_first": deltas}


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
            if marker in (0xC0, 0xC1, 0xC2):
                height, width = struct.unpack(">HH", data[index + 5:index + 9])
                return {"format": "jpeg", "width": width, "height": height}
            if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
                index += 2
                continue
            segment_length = struct.unpack(">H", data[index + 2:index + 4])[0]
            index += 2 + segment_length
        return {"format": "jpeg", "width": None, "height": None}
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


def download_image(
    url: str,
    destination: Path,
    session: Any = None,
    timeout: int = 30,
    max_bytes: int = MAX_IMAGE_BYTES,
) -> Dict[str, Any]:
    """Stream-download an image with size cap and content-type check.

    Writes atomically and returns image metadata. ``session`` is any
    object with a requests-compatible ``get`` (injectable for tests).
    """
    if session is None:
        import requests

        session = requests
    response = session.get(
        url,
        headers={"User-Agent": BROWSER_UA},
        timeout=timeout,
        stream=True,
    )
    try:
        response.raise_for_status()
        content_type = ""
        headers = getattr(response, "headers", {}) or {}
        content_type = str(headers.get("Content-Type", "")).split(";")[0].strip().lower()
        if content_type and content_type not in IMAGE_CONTENT_TYPES:
            raise ValueError(f"unexpected content type: {content_type}")
        chunks = []
        total = 0
        for chunk in response.iter_content(chunk_size=65536):
            if not chunk:
                continue
            total += len(chunk)
            if total > max_bytes:
                raise ValueError(
                    f"image exceeds the {max_bytes // (1024 * 1024)} MB size cap"
                )
            chunks.append(chunk)
        data = b"".join(chunks)
    finally:
        close = getattr(response, "close", None)
        if callable(close):
            close()
    atomic_write_bytes(Path(destination), data)
    return image_metadata(data, content_type)
