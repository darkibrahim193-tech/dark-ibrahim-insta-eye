# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Timestamped profile snapshots and change tracking.

Snapshots are local JSON files saved under
``<report_dir>/<username>/snapshots/``. Diffing the latest two shows
exactly what changed between captures.
"""

from __future__ import annotations

import errno
import json
import logging
import math
import os
import re
import stat
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Union

if TYPE_CHECKING:
    from typing import TypeGuard

from .analysis import metadata_completeness
from .storage import atomic_write_text
from .validation import confined_path, validate_username

logger = logging.getLogger("insta_eye.snapshots")

TRACKED_FIELDS = (
    "username",
    "full_name",
    "biography",
    "external_url",
    "followers",
    "following",
    "posts",
    "is_private",
    "is_verified",
    "is_business_account",
    "profile_pic_url",
)


MAX_SNAPSHOT_BYTES = 5 * 1024 * 1024
MAX_RETENTION = 500
_TEXT_FIELDS = frozenset({
    "username", "full_name", "biography", "external_url",
    "profile_pic_url",
})
_COUNT_FIELDS = frozenset({"followers", "following", "posts"})
_FLAG_FIELDS = frozenset({
    "is_private", "is_verified", "is_business_account",
})
_STAMP_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


def _timestamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _clean_stamp(value: Any) -> str:
    """A filename-safe capture stamp, or ``""`` when unusable.

    The stamp becomes part of the snapshot filename, so path
    separators and parent references are refused outright.
    """
    text = value if isinstance(value, str) else ""
    text = text.strip()
    if not _STAMP_RE.match(text) or ".." in text:
        return ""
    return text


def _sanitize_profile(profile: Any) -> Dict[str, Any]:
    """Tracked fields with bounded, correctly typed values only.

    Text is bounded, counts are bounded non-negative ints and
    flags are real booleans; anything else is stored as None
    (unknown) instead of being written to disk verbatim, so a
    corrupt payload cannot bloat or poison the history.
    """
    source = profile if isinstance(profile, dict) else {}
    clean: Dict[str, Any] = {}
    for field in TRACKED_FIELDS:
        value = source.get(field)
        if field in _TEXT_FIELDS:
            clean[field] = (
                value[:10000] if isinstance(value, str) else None
            )
        elif field in _COUNT_FIELDS:
            clean[field] = (
                value
                if isinstance(value, int)
                and not isinstance(value, bool)
                and 0 <= value <= 999_999_999_999
                else None
            )
        elif field in _FLAG_FIELDS:
            clean[field] = value if isinstance(value, bool) else None
        else:
            clean[field] = None
    return clean


def _sanitize_unavailable(value: Any) -> Dict[str, str]:
    """Availability evidence for tracked fields only, bounded."""
    if not isinstance(value, dict):
        return {}
    clean: Dict[str, str] = {}
    for field in TRACKED_FIELDS:
        category = value.get(field)
        if isinstance(category, str) and category.strip():
            clean[field] = "".join(
                ch for ch in category.strip()[:64]
                if ord(ch) >= 0x20 and ord(ch) != 0x7F
            )
    return {k: v for k, v in clean.items() if v}


def _record_username(record: Dict[str, Any]) -> str:
    profile = record.get("profile")
    if isinstance(profile, dict):
        name = profile.get("username")
        if isinstance(name, str):
            return name.strip().lower()
    return ""


def snapshot_dir(report_dir: Path, username: str) -> Path:
    valid, name, reasons = validate_username(username)
    if not valid:
        raise ValueError("invalid username: " + "; ".join(reasons))
    return confined_path(Path(report_dir), name.lower(), "snapshots")


def save_snapshot(
    report_dir: Path,
    profile: Dict[str, Any],
    retention: int = 20,
    timestamp: Optional[str] = None,
) -> Path:
    """Save a timestamped snapshot and prune old ones to ``retention``."""
    if not isinstance(profile, dict):
        raise ValueError("snapshot profile must be a mapping")
    username = str(profile.get("username", ""))
    folder = snapshot_dir(report_dir, username)
    folder.mkdir(parents=True, exist_ok=True)
    stamp = _clean_stamp(timestamp) if timestamp else _timestamp()
    if not stamp:
        raise ValueError("invalid snapshot timestamp")
    record = {
        "captured_at": stamp,
        "profile": _sanitize_profile(profile),
        # Availability evidence, so a later diff can tell a real
        # change from a field that simply could not be collected.
        "unavailable_fields": _sanitize_unavailable(
            profile.get("unavailable_fields")
        ),
    }
    path = folder / f"snapshot-{stamp}.json"
    counter = 1
    while path.exists() or path.is_symlink():
        counter += 1
        path = folder / f"snapshot-{stamp}-{counter}.json"
    atomic_write_text(path, json.dumps(record, indent=2, ensure_ascii=False) + "\n")
    prune_snapshots(folder, retention)
    return path


_SNAPSHOT_RE = re.compile(r"^snapshot-(.+?)(?:-(\d+))?\.json$")


def _snapshot_sort_key(path: Path) -> tuple:
    """Chronological key: stamp first, then same-second counter.

    Plain name sorting puts ``snapshot-<stamp>-2.json`` before
    ``snapshot-<stamp>.json`` ('-' < '.'), which would treat the
    newest same-second snapshot as the oldest.
    """
    match = _SNAPSHOT_RE.match(path.name)
    if not match:
        return (path.name, 0)
    return (match.group(1), int(match.group(2) or 1))


def _bounded_retention(retention: Any) -> int:
    if isinstance(retention, bool):
        return 20
    try:
        value = int(retention)
    except (TypeError, ValueError, OverflowError):
        return 20
    return max(1, min(value, MAX_RETENTION))


def prune_snapshots(folder: Path, retention: int) -> int:
    """Keep only the newest ``retention`` snapshots; return removed count.

    Retention is clamped to the same 1-500 range the config
    allows, so history growth stays bounded on a phone. Only
    regular files are pruned automatically; symlinks and
    directories are left for the explicit clear-history flow.
    """
    keep = _bounded_retention(retention)
    files = sorted(Path(folder).glob("snapshot-*.json"), key=_snapshot_sort_key)
    excess = files[: max(0, len(files) - keep)]
    removed = 0
    for old in excess:
        try:
            if old.is_symlink() or not old.is_file():
                continue
            old.unlink()
            removed += 1
        except OSError:
            logger.warning("could not prune old snapshot %s", old)
    return removed


def list_snapshots(report_dir: Path, username: str) -> List[Path]:
    """All snapshot files for a user, oldest first."""
    folder = snapshot_dir(report_dir, username)
    if not folder.is_dir():
        return []
    return sorted(folder.glob("snapshot-*.json"), key=_snapshot_sort_key)


def _reject_constant(value: str) -> Any:
    raise ValueError(f"non-finite JSON value: {value}")


def load_snapshot(path: Path) -> Dict[str, Any]:
    """Load one snapshot record from disk.

    Symlinks are never followed, the read is bounded, non-finite
    JSON numbers (NaN/Infinity) are rejected, and the record is
    returned with sanitized tracked fields so a tampered file
    cannot inject unbounded or wrongly typed values into a diff.
    """
    target = Path(path)
    if target.is_symlink():
        raise ValueError(f"snapshot is a symlink and is not followed: {path}")
    flags = os.O_RDONLY
    flags |= getattr(os, "O_NOFOLLOW", 0)
    flags |= getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(target, flags)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise ValueError(
                f"snapshot is a symlink and is not followed: {path}"
            ) from exc
        raise
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise ValueError(f"not a snapshot file: {path}")
        if info.st_size > MAX_SNAPSHOT_BYTES:
            raise ValueError(f"snapshot file is too large: {path}")
        chunks: List[bytes] = []
        remaining = MAX_SNAPSHOT_BYTES + 1
        while remaining > 0:
            chunk = os.read(fd, min(65536, remaining))
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        raw = b"".join(chunks)
    finally:
        os.close(fd)
    if len(raw) > MAX_SNAPSHOT_BYTES:
        raise ValueError(f"snapshot file is too large: {path}")
    data = json.loads(
        raw.decode("utf-8"), parse_constant=_reject_constant
    )
    if not isinstance(data, dict) or not isinstance(data.get("profile"), dict):
        raise ValueError(f"not a snapshot file: {path}")
    return {
        "captured_at": _clean_stamp(data.get("captured_at")),
        "profile": _sanitize_profile(data["profile"]),
        "unavailable_fields": _sanitize_unavailable(
            data.get("unavailable_fields")
        ),
    }


def diff_profiles(
    older: Dict[str, Any], newer: Dict[str, Any]
) -> Dict[str, Dict[str, Any]]:
    """Field-by-field diff with numeric deltas where applicable."""
    changes: Dict[str, Dict[str, Any]] = {}
    for field in TRACKED_FIELDS:
        before, after = older.get(field), newer.get(field)
        if before == after and type(before) is type(after):
            continue
        entry: Dict[str, Any] = {"before": before, "after": after}
        if _finite_number(before) and _finite_number(after):
            entry["delta"] = after - before
        changes[field] = entry
    return changes


def _finite_number(value: Any) -> "TypeGuard[Union[int, float]]":
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def classify_snapshot_diff(
    older: Dict[str, Any],
    newer: Dict[str, Any],
    older_unavailable: Optional[Dict[str, Any]] = None,
    newer_unavailable: Optional[Dict[str, Any]] = None,
) -> Dict[str, Dict[str, Any]]:
    """Classify every tracked field between two observations.

    Statuses: ``unchanged``, ``changed`` (both sides collected and
    different), ``newly_available``, ``newly_unavailable`` and
    ``missing_evidence`` (at least one side could not be
    collected, so no change claim is made). A field that is
    unavailable now is never reported as changed.
    """
    older_unavailable = older_unavailable or {}
    newer_unavailable = newer_unavailable or {}
    result: Dict[str, Dict[str, Any]] = {}
    for field in TRACKED_FIELDS:
        before, after = older.get(field), newer.get(field)
        was_unavailable = field in older_unavailable
        is_unavailable = field in newer_unavailable
        non_finite = any(
            isinstance(value, float) and not math.isfinite(value)
            for value in (before, after)
        )
        if non_finite and not (was_unavailable or is_unavailable):
            # NaN/Infinity is corrupt evidence, not a change.
            status = "missing_evidence"
        elif was_unavailable and is_unavailable:
            status = "missing_evidence"
        elif was_unavailable:
            status = "newly_available"
        elif is_unavailable:
            status = "newly_unavailable"
        elif before == after and type(before) is type(after):
            status = "unchanged"
        else:
            status = "changed"
        entry: Dict[str, Any] = {
            "status": status,
            "before": before,
            "after": after,
        }
        if status == "changed" and _finite_number(before) \
                and _finite_number(after):
            entry["delta"] = after - before
        if is_unavailable:
            entry["unavailable_reason"] = str(newer_unavailable[field])
        result[field] = entry
    return result


def clear_snapshots(report_dir: Path, username: str) -> int:
    """Delete all snapshots for one user; explicit user action only.

    Returns how many files were removed. Nothing else in the
    user's output folder is touched.
    """
    removed = 0
    for path in list_snapshots(report_dir, username):
        try:
            if path.is_dir() and not path.is_symlink():
                continue
            path.unlink()
            removed += 1
        except OSError:
            logger.warning("could not delete snapshot %s", path)
    return removed


def latest_diff(report_dir: Path, username: str) -> Optional[Dict[str, Any]]:
    """Diff the latest two readable snapshots for this username.

    Corrupted, symlinked or wrong-username records are skipped
    (and counted in ``skipped_unreadable``) instead of losing the
    whole diff or attributing another account's snapshot to this
    username. Returns None when fewer than two readable snapshots
    for the username exist in the bounded scan.
    """
    files = list_snapshots(report_dir, username)
    if len(files) < 2:
        return None
    wanted = username.strip().lower()
    readable: List[Any] = []
    skipped = 0
    for path in reversed(files[-MAX_RETENTION:]):
        try:
            record = load_snapshot(path)
        except (OSError, ValueError, RecursionError):
            skipped += 1
            continue
        if _record_username(record) != wanted:
            skipped += 1
            continue
        readable.append((path, record))
        if len(readable) == 2:
            break
    if len(readable) < 2:
        logger.warning("snapshot diff unavailable (readable=%d)", len(readable))
        return None
    (newer_path, newer), (older_path, older) = readable
    classified = classify_snapshot_diff(
        older["profile"],
        newer["profile"],
        older.get("unavailable_fields")
        if isinstance(older.get("unavailable_fields"), dict) else {},
        newer.get("unavailable_fields")
        if isinstance(newer.get("unavailable_fields"), dict) else {},
    )
    # ``changes`` keeps its original shape but now contains only
    # fields collected on both sides that really differ; fields
    # that became unavailable are reported separately, never as
    # changes.
    changes = {
        field: {
            key: entry[key]
            for key in ("before", "after", "delta") if key in entry
        }
        for field, entry in classified.items()
        if entry["status"] == "changed"
    }
    return {
        "username": username.lower(),
        "from": older.get("captured_at") or _filename_stamp(older_path),
        "to": newer.get("captured_at") or _filename_stamp(newer_path),
        "skipped_unreadable": skipped,
        "changes": changes,
        "field_status": classified,
    }


# Bounded scans: snapshot retention is capped at 500 by config, and
# inventory/trend reads never walk an unbounded directory.
MAX_SNAPSHOT_SCAN = 500
TREND_LIMIT = 10
_RESTRICTED_CATEGORIES = frozenset(
    {"login_required", "private", "forbidden", "checkpoint",
     "session_expired"}
)


def _filename_stamp(path: Path) -> str:
    match = _SNAPSHOT_RE.match(path.name)
    return match.group(1) if match else path.name


def snapshot_inventory(
    report_dir: Path, username: str, limit: int = MAX_SNAPSHOT_SCAN
) -> Dict[str, Any]:
    """Bounded, symlink-safe inventory of one user's snapshots.

    Each entry reports filename, capture stamp, size and whether
    the record is readable. Symlinks are never followed and
    corrupted records are listed as unreadable instead of raising,
    so the clear-history flow can show exactly what would be
    deleted before the operator confirms.
    """
    files = list_snapshots(report_dir, username)
    bounded = files[-max(0, limit):] if limit else []
    entries: List[Dict[str, Any]] = []
    # Total size covers every snapshot, not only the listed
    # newest ones, so the clear-history confirmation is exact.
    total_bytes = 0
    for path in files:
        try:
            total_bytes += int(path.lstat().st_size)
        except OSError:
            continue
    for path in bounded:
        entry: Dict[str, Any] = {
            "filename": path.name,
            "captured_at": _filename_stamp(path),
            "size_bytes": 0,
            "readable": False,
            "note": "",
        }
        try:
            info = path.lstat()
        except OSError:
            entry["note"] = "unreadable (file unavailable)"
            entries.append(entry)
            continue
        entry["size_bytes"] = int(info.st_size)
        if path.is_symlink():
            entry["note"] = "unreadable (symlink, not followed)"
            entries.append(entry)
            continue
        try:
            record = load_snapshot(path)
        except (OSError, ValueError, RecursionError):
            entry["note"] = "unreadable (corrupted snapshot)"
            entries.append(entry)
            continue
        if _record_username(record) != username.strip().lower():
            entry["note"] = "unreadable (different username)"
            entries.append(entry)
            continue
        entry["readable"] = True
        if record.get("captured_at"):
            entry["captured_at"] = str(record["captured_at"])
        entries.append(entry)
    return {
        "username": username.lower(),
        "count": len(files),
        "listed": len(entries),
        "truncated": len(files) > len(bounded),
        "total_bytes": total_bytes,
        "entries": entries,
    }


def _snapshot_completeness(record: Dict[str, Any]) -> Dict[str, Any]:
    """Metadata completeness of one stored snapshot record.

    Computed only from fields stored in the snapshot (the tracked
    fields plus their availability evidence); no new fetch is made
    and restricted/unavailable fields never count as collected.
    """
    profile = record.get("profile") or {}
    unavailable = record.get("unavailable_fields")
    if not isinstance(unavailable, dict):
        unavailable = {}
    fields: Dict[str, Dict[str, Any]] = {}
    for field in TRACKED_FIELDS:
        category = unavailable.get(field)
        value = profile.get(field)
        if category in _RESTRICTED_CATEGORIES:
            availability = "restricted"
        elif category is not None:
            availability = "unavailable"
        elif value is None or value == "":
            availability = "empty"
        else:
            availability = "available"
        fields[field] = {"availability": availability}
    return metadata_completeness(fields)


def snapshot_completeness_trend(
    report_dir: Path, username: str, limit: int = TREND_LIMIT
) -> List[Dict[str, Any]]:
    """Completeness of the latest snapshots, oldest first.

    Bounded to the newest ``limit`` snapshots. Unreadable records
    keep their place in the timeline with ``percent_available``
    set to None; no completeness value is invented for them.
    """
    files = list_snapshots(report_dir, username)[-max(0, limit):]
    trend: List[Dict[str, Any]] = []
    for path in files:
        entry: Dict[str, Any] = {
            "filename": path.name,
            "captured_at": _filename_stamp(path),
            "readable": False,
            "percent_available": None,
            "available": None,
            "total_fields": len(TRACKED_FIELDS),
        }
        if path.is_symlink():
            trend.append(entry)
            continue
        try:
            record = load_snapshot(path)
        except (OSError, ValueError, RecursionError):
            trend.append(entry)
            continue
        if _record_username(record) != username.strip().lower():
            trend.append(entry)
            continue
        completeness = _snapshot_completeness(record)
        entry["readable"] = True
        if record.get("captured_at"):
            entry["captured_at"] = str(record["captured_at"])
        entry["percent_available"] = completeness["percent_available"]
        entry["available"] = completeness["available"]
        entry["empty"] = completeness["empty"]
        entry["restricted"] = completeness["restricted"]
        entry["unavailable"] = completeness["unavailable"]
        trend.append(entry)
    return trend
