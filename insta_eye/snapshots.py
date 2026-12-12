"""Timestamped profile snapshots and change tracking.

Snapshots are local JSON files saved under
``<report_dir>/<username>/snapshots/``. Diffing the latest two shows
exactly what changed between captures.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from .storage import atomic_write_text
from .validation import confined_path, validate_username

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


def _timestamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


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
    username = str(profile.get("username", ""))
    folder = snapshot_dir(report_dir, username)
    folder.mkdir(parents=True, exist_ok=True)
    stamp = timestamp or _timestamp()
    record = {
        "captured_at": stamp,
        "profile": {field: profile.get(field) for field in TRACKED_FIELDS},
    }
    path = folder / f"snapshot-{stamp}.json"
    counter = 1
    while path.exists():
        counter += 1
        path = folder / f"snapshot-{stamp}-{counter}.json"
    atomic_write_text(path, json.dumps(record, indent=2, ensure_ascii=False) + "\n")
    prune_snapshots(folder, retention)
    return path


def prune_snapshots(folder: Path, retention: int) -> int:
    """Keep only the newest ``retention`` snapshots; return removed count."""
    files = sorted(Path(folder).glob("snapshot-*.json"))
    excess = files[: max(0, len(files) - max(1, retention))]
    for old in excess:
        try:
            old.unlink()
        except OSError:
            pass
    return len(excess)


def list_snapshots(report_dir: Path, username: str) -> List[Path]:
    """All snapshot files for a user, oldest first."""
    folder = snapshot_dir(report_dir, username)
    if not folder.is_dir():
        return []
    return sorted(folder.glob("snapshot-*.json"))


def load_snapshot(path: Path) -> Dict[str, Any]:
    """Load one snapshot record from disk."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or "profile" not in data:
        raise ValueError(f"not a snapshot file: {path}")
    return data


def diff_profiles(
    older: Dict[str, Any], newer: Dict[str, Any]
) -> Dict[str, Dict[str, Any]]:
    """Field-by-field diff with numeric deltas where applicable."""
    changes: Dict[str, Dict[str, Any]] = {}
    for field in TRACKED_FIELDS:
        before, after = older.get(field), newer.get(field)
        if before == after:
            continue
        entry: Dict[str, Any] = {"before": before, "after": after}
        if isinstance(before, (int, float)) and isinstance(after, (int, float)):
            entry["delta"] = after - before
        changes[field] = entry
    return changes


def latest_diff(report_dir: Path, username: str) -> Optional[Dict[str, Any]]:
    """Diff the latest two snapshots, or None when fewer than two exist."""
    files = list_snapshots(report_dir, username)
    if len(files) < 2:
        return None
    older = load_snapshot(files[-2])
    newer = load_snapshot(files[-1])
    return {
        "username": username.lower(),
        "from": older.get("captured_at"),
        "to": newer.get("captured_at"),
        "changes": diff_profiles(older["profile"], newer["profile"]),
    }
