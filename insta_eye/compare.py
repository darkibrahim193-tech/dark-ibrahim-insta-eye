"""Followers/following intelligence from legitimately obtained lists.

Lists come from the tool's own fetch modules or from files the user
provides. All comparisons are case-insensitive set operations with a
duplicate report.
"""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from typing import Dict, Iterable, List

from .storage import atomic_write_text, dedupe_preserving_order
from .validation import normalize_username, validate_username


def clean_usernames(items: Iterable[str]) -> List[str]:
    """Normalize usernames, dropping blanks and invalid entries."""
    cleaned: List[str] = []
    for item in items:
        valid, name, _ = validate_username(str(item))
        if valid:
            cleaned.append(name.lower())
    return cleaned


def duplicate_report(items: Iterable[str]) -> Dict[str, object]:
    """Report duplicates in a username list (case-insensitive)."""
    names = clean_usernames(items)
    counts: Dict[str, int] = {}
    for name in names:
        counts[name] = counts.get(name, 0) + 1
    duplicates = {name: count for name, count in sorted(counts.items()) if count > 1}
    return {
        "total_entries": len(names),
        "unique_entries": len(counts),
        "duplicate_entries": sum(count - 1 for count in duplicates.values()),
        "duplicates": duplicates,
    }


def compare_follow_lists(
    followers: Iterable[str], following: Iterable[str]
) -> Dict[str, object]:
    """Mutuals, non-followers (don't follow back) and fans."""
    follower_set = set(clean_usernames(followers))
    following_set = set(clean_usernames(following))
    mutual = sorted(follower_set & following_set)
    non_followers = sorted(following_set - follower_set)
    fans = sorted(follower_set - following_set)
    return {
        "followers_count": len(follower_set),
        "following_count": len(following_set),
        "mutual": mutual,
        "mutual_count": len(mutual),
        "non_followers": non_followers,
        "non_followers_count": len(non_followers),
        "fans": fans,
        "fans_count": len(fans),
    }


def read_username_file(path: Path) -> List[str]:
    """Read usernames from a TXT (one per line), CSV or JSON file."""
    file_path = Path(path).expanduser()
    text = file_path.read_text(encoding="utf-8", errors="replace")
    suffix = file_path.suffix.lower()
    names: List[str] = []
    if suffix == ".json":
        data = json.loads(text)
        if isinstance(data, dict):
            for key in ("followers", "following", "usernames", "users"):
                if isinstance(data.get(key), list):
                    data = data[key]
                    break
        if isinstance(data, list):
            for entry in data:
                if isinstance(entry, dict):
                    names.append(str(entry.get("username", "")))
                else:
                    names.append(str(entry))
    elif suffix == ".csv":
        reader = csv.reader(io.StringIO(text))
        rows = [row for row in reader if row]
        if rows and rows[0][0].strip().lower() in ("username", "user", "name"):
            rows = rows[1:]
        names = [row[0] for row in rows]
    else:
        names = [line.split()[0] for line in text.splitlines() if line.strip()]
    return dedupe_preserving_order(clean_usernames(names))


def export_usernames(path: Path, usernames: Iterable[str], fmt: str) -> Path:
    """Export a username list as TXT, JSON or CSV (atomic write)."""
    names = dedupe_preserving_order(clean_usernames(usernames))
    fmt = fmt.lower().lstrip(".")
    target = Path(path)
    if target.suffix.lower() != "." + fmt:
        target = target.with_suffix("." + fmt)
    if fmt == "json":
        content = json.dumps(
            {"count": len(names), "usernames": names}, indent=2
        ) + "\n"
    elif fmt == "csv":
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(["username"])
        for name in names:
            writer.writerow([name])
        content = buffer.getvalue()
    elif fmt == "txt":
        content = "\n".join(names) + ("\n" if names else "")
    else:
        raise ValueError(f"unsupported export format: {fmt}")
    return atomic_write_text(target, content)
