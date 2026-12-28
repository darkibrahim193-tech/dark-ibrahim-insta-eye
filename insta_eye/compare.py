# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Followers/following intelligence from legitimately obtained lists.

Lists come from the tool's own fetch modules or from files the user
provides. All comparisons are case-insensitive set operations with a
duplicate report.
"""

from __future__ import annotations

import csv
import errno
import io
import json
import math
import os
import stat
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional

from .reports import build_report_envelope, render_json
from .storage import atomic_write_text, dedupe_preserving_order
from .validation import parse_profile_reference, validate_username

MAX_LIST_FILE_BYTES = 20 * 1024 * 1024  # 20 MB of usernames is plenty
MAX_LIST_ROWS = 2000000  # row bound alongside the byte bound

# Module 6 checkpoints hold only usernames already collected for a
# local export. The schema is explicit and versioned so a damaged or
# mismatched file can be ignored safely instead of being merged.
CHECKPOINT_SCHEMA_VERSION = 1
MAX_CHECKPOINT_BYTES = 8 * 1024 * 1024
MAX_CHECKPOINT_USERNAMES = 100000
# A resumed list older than this is flagged so the operator can
# decide whether merging it still makes sense; it is never
# discarded silently.
CHECKPOINT_STALE_DAYS = 30
FOLLOW_LIST_KINDS = ("followers", "following")
_CHECKPOINT_KEYS = frozenset({
    "schema_version", "target", "list", "cap", "updated_at",
    "usernames",
})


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


def checkpoint_path(folder: Path, kind: str) -> Path:
    """Local checkpoint path for one followers/following list."""
    if kind not in FOLLOW_LIST_KINDS:
        raise ValueError(f"unsupported follow list: {kind}")
    return Path(folder) / f"{kind}.checkpoint.json"


def _checkpoint_result(
    status: str,
    reason: str = "",
    usernames: Optional[List[str]] = None,
    cap: int = 0,
    updated_at: str = "",
    duplicates_removed: int = 0,
    age_days: Optional[int] = None,
) -> Dict[str, Any]:
    return {
        "status": status,
        "reason": reason,
        "usernames": list(usernames or []),
        "cap": cap,
        "updated_at": updated_at,
        "duplicates_removed": duplicates_removed,
        "age_days": age_days,
        "stale": bool(
            age_days is not None and age_days > CHECKPOINT_STALE_DAYS
        ),
    }


def _parse_checkpoint_time(value: Any) -> Optional[datetime]:
    """Parse a checkpoint timestamp; ``None`` when not ISO-8601."""
    if (
        not isinstance(value, str)
        or not value.strip()
        or len(value) > 64
        or any(ord(char) < 32 for char in value)
    ):
        return None
    text = value.strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def load_follow_checkpoint(
    path: Path, target: str, kind: str
) -> Dict[str, Any]:
    """Read and strictly validate a module 6 checkpoint.

    The result status is ``missing``, ``valid``, ``corrupted``,
    ``mismatch`` or ``symlink``. Anything other than ``valid`` must
    be ignored by the caller; this function never modifies the file
    or any export. Symlinks are not followed.
    """
    checkpoint = Path(path)
    if kind not in FOLLOW_LIST_KINDS:
        return _checkpoint_result("corrupted", "unknown list type")
    valid_target, normalized_target, _ = validate_username(target)
    if not valid_target:
        return _checkpoint_result("mismatch", "invalid target")
    try:
        if checkpoint.is_symlink():
            return _checkpoint_result(
                "symlink", "checkpoint is a symlink and is not followed"
            )
        if not checkpoint.exists():
            return _checkpoint_result("missing")
    except OSError:
        return _checkpoint_result(
            "corrupted", "checkpoint could not be read"
        )
    # Open without following a symlink swapped in after the check
    # above, verify the opened object itself is a regular file,
    # and read at most one byte past the bound so a growing or
    # hostile file cannot exhaust memory on a low-memory phone.
    flags = os.O_RDONLY
    flags |= getattr(os, "O_NOFOLLOW", 0)
    flags |= getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(checkpoint, flags)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            return _checkpoint_result(
                "symlink", "checkpoint is a symlink and is not followed"
            )
        return _checkpoint_result(
            "corrupted", "checkpoint could not be read"
        )
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            return _checkpoint_result(
                "corrupted", "checkpoint is not a regular file"
            )
        if info.st_size > MAX_CHECKPOINT_BYTES:
            return _checkpoint_result(
                "corrupted", "checkpoint is larger than the safety bound"
            )
        chunks: List[bytes] = []
        remaining = MAX_CHECKPOINT_BYTES + 1
        while remaining > 0:
            chunk = os.read(fd, min(65536, remaining))
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        raw = b"".join(chunks)
    except OSError:
        return _checkpoint_result(
            "corrupted", "checkpoint could not be read"
        )
    finally:
        os.close(fd)
    if len(raw) > MAX_CHECKPOINT_BYTES:
        return _checkpoint_result(
            "corrupted", "checkpoint is larger than the safety bound"
        )
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        return _checkpoint_result(
            "corrupted", "checkpoint is not valid JSON"
        )
    if not isinstance(data, dict) or set(data) != _CHECKPOINT_KEYS:
        return _checkpoint_result(
            "corrupted", "checkpoint schema is not recognized"
        )
    if (
        data.get("schema_version") != CHECKPOINT_SCHEMA_VERSION
        or isinstance(data.get("schema_version"), bool)
    ):
        return _checkpoint_result(
            "corrupted", "checkpoint schema version is not supported"
        )
    stored_target = data.get("target")
    stored_kind = data.get("list")
    if (
        not isinstance(stored_target, str)
        or stored_target.lower() != normalized_target.lower()
        or stored_kind != kind
    ):
        return _checkpoint_result(
            "mismatch", "checkpoint belongs to a different target or list"
        )
    cap = data.get("cap")
    if (
        not isinstance(cap, int)
        or isinstance(cap, bool)
        or not 1 <= cap <= MAX_CHECKPOINT_USERNAMES
    ):
        return _checkpoint_result(
            "corrupted", "checkpoint cap is invalid"
        )
    updated_at = data.get("updated_at")
    parsed_time = _parse_checkpoint_time(updated_at)
    if parsed_time is None:
        return _checkpoint_result(
            "corrupted", "checkpoint timestamp is invalid"
        )
    raw_names = data.get("usernames")
    if (
        not isinstance(raw_names, list)
        or len(raw_names) > MAX_CHECKPOINT_USERNAMES
        or any(not isinstance(name, str) for name in raw_names)
    ):
        return _checkpoint_result(
            "corrupted", "checkpoint username list is invalid"
        )
    cleaned = clean_usernames(raw_names)
    if len(cleaned) != len(raw_names):
        return _checkpoint_result(
            "corrupted", "checkpoint contains an invalid username"
        )
    names = dedupe_preserving_order(cleaned)
    age_days = max(
        0, (datetime.now(timezone.utc) - parsed_time).days
    )
    return _checkpoint_result(
        "valid",
        usernames=names,
        cap=cap,
        updated_at=str(updated_at),
        duplicates_removed=len(cleaned) - len(names),
        age_days=age_days,
    )


def write_follow_checkpoint(
    path: Path,
    target: str,
    kind: str,
    cap: int,
    usernames: Iterable[str],
    updated_at: Optional[str] = None,
) -> Path:
    """Atomically write a bounded, owner-only module 6 checkpoint.

    Only the target, list type, cap, timestamp and collected
    usernames are stored: never credentials or session data.
    """
    checkpoint = Path(path)
    if kind not in FOLLOW_LIST_KINDS:
        raise ValueError(f"unsupported follow list: {kind}")
    valid_target, normalized_target, reasons = validate_username(target)
    if not valid_target:
        raise ValueError("invalid username: " + "; ".join(reasons))
    if (
        not isinstance(cap, int)
        or isinstance(cap, bool)
        or not 1 <= cap <= MAX_CHECKPOINT_USERNAMES
    ):
        raise ValueError("checkpoint cap must be between 1 and 100000")
    if checkpoint.is_symlink():
        raise ValueError("checkpoint path is a symlink and is not followed")
    if updated_at is not None and _parse_checkpoint_time(updated_at) is None:
        raise ValueError("checkpoint timestamp is invalid")
    names = dedupe_preserving_order(clean_usernames(usernames))
    if len(names) > MAX_CHECKPOINT_USERNAMES:
        raise ValueError("checkpoint contains too many usernames")
    payload = {
        "schema_version": CHECKPOINT_SCHEMA_VERSION,
        "target": normalized_target.lower(),
        "list": kind,
        "cap": cap,
        "updated_at": updated_at or datetime.now(timezone.utc).isoformat(),
        "usernames": names,
    }
    content = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    if len(content.encode("utf-8")) > MAX_CHECKPOINT_BYTES:
        raise ValueError("checkpoint is larger than the safety bound")
    written = atomic_write_text(checkpoint, content)
    try:
        os.chmod(written, 0o600)
    except OSError:
        # Atomic writes already create owner-only files on POSIX;
        # filesystems without POSIX modes keep their native ACLs.
        pass
    return written


def clear_follow_checkpoint(path: Path) -> bool:
    """Remove a regular checkpoint file; never follow a symlink."""
    checkpoint = Path(path)
    try:
        if checkpoint.is_symlink() or not checkpoint.is_file():
            return False
        checkpoint.unlink()
    except OSError:
        return False
    return True


def _invalid_reason_category(reasons: List[str]) -> str:
    """One short category for a rejected row's broken rules."""
    joined = " ".join(reasons)
    if "empty" in joined:
        return "empty"
    if "not a username" in joined:
        return "not a username value"
    if "path separators" in joined:
        return "path separators"
    if "longer than 30" in joined:
        return "longer than 30 characters"
    # Match the dot-placement rules exactly: the invalid-characters
    # rule also mentions "dots", and a substring check for "dot"
    # mislabelled every invalid-character row as dot placement.
    if "start with a dot" in joined or "end with a dot" in joined \
            or "consecutive dots" in joined:
        return "dot placement"
    return "invalid characters"


def _read_list_bytes(file_path: Path) -> bytes:
    """Bounded, symlink-safe read of a user-provided list file.

    The descriptor is opened with O_NOFOLLOW where available and
    fstat-checked, and at most one byte past the size bound is
    read, so a file swapped or grown after the checks cannot be
    followed or loaded without bound.
    """
    if file_path.is_symlink():
        raise ValueError(
            f"list file is a symlink and is not followed: {file_path}"
        )
    flags = os.O_RDONLY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    if hasattr(os, "O_NONBLOCK"):
        flags |= os.O_NONBLOCK
    try:
        fd = os.open(file_path, flags)
    except FileNotFoundError:
        raise ValueError(
            f"list file not found or not a file: {file_path}"
        ) from None
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise ValueError(
                "list file is a symlink and is not followed: "
                f"{file_path}"
            ) from None
        raise
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise ValueError(
                f"list file not found or not a file: {file_path}"
            )
        if info.st_size > MAX_LIST_FILE_BYTES:
            raise ValueError(
                "list file is larger than "
                f"{MAX_LIST_FILE_BYTES // (1024 * 1024)} MB"
            )
        chunks: List[bytes] = []
        remaining = MAX_LIST_FILE_BYTES + 1
        while remaining > 0:
            chunk = os.read(fd, min(1024 * 1024, remaining))
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        raw = b"".join(chunks)
    finally:
        os.close(fd)
    if len(raw) > MAX_LIST_FILE_BYTES:
        raise ValueError(
            "list file is larger than "
            f"{MAX_LIST_FILE_BYTES // (1024 * 1024)} MB"
        )
    return raw


def _decode_list_text(raw: bytes) -> str:
    """Decode list bytes: UTF-8 (BOM tolerated) or UTF-16 with BOM.

    Phone and Windows editors commonly save UTF-8-with-BOM or
    UTF-16; both used to corrupt or lose the first/all rows.
    Undecodable bytes become replacement characters, which then
    fail username validation and are counted as invalid rows.
    """
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace")
    return raw.decode("utf-8-sig", errors="replace")


def _json_entry_name(entry: Any) -> Any:
    """Username value from one JSON entry, or a non-string marker.

    Objects may carry ``username``/``user``/``name``. Plain numbers
    keep their digits (a numeric username); booleans, null, floats
    and nested lists/objects are not usernames and must be counted
    invalid instead of stringified into plausible names such as
    "true" or "none".
    """
    if isinstance(entry, dict):
        for key in ("username", "user", "name"):
            if key in entry:
                return _json_entry_name(entry[key])
        return None
    if isinstance(entry, bool) or entry is None:
        return None
    if isinstance(entry, int):
        return str(entry)
    if isinstance(entry, str):
        return entry
    return None


def _list_metadata(source: Mapping[str, Any]) -> Dict[str, Any]:
    """Honest module 6 export metadata carried with a JSON list."""
    metadata: Dict[str, Any] = {}
    kind = source.get("list")
    if kind in FOLLOW_LIST_KINDS:
        metadata["list"] = kind
    for key in ("partial", "capped"):
        if source.get(key) is True:
            metadata[key] = True
    for key in ("count", "reported_count", "cap"):
        value = source.get(key)
        if isinstance(value, int) and not isinstance(value, bool) \
                and value >= 0:
            metadata[key] = min(value, 10 ** 12)
    return metadata


def read_username_file_detailed(path: Path) -> Dict[str, Any]:
    """Read a username list file with full row accounting.

    Accepted inputs: TXT (one username per line, first token used),
    CSV (a ``username``/``user``/``name`` column when a header names
    one, otherwise the first column; comma, semicolon and tab
    delimiters) and JSON (a list, an object with a
    followers/following/usernames/users list, or the module 6
    report envelope). Entries may be plain usernames, ``@name`` or
    Instagram profile URLs. Comparison is case-insensitive:
    entries are lowercased, duplicates counted and invalid rows
    counted by reason instead of silently dropped. Module 6
    envelope metadata (list kind, partial/capped, reported count)
    is surfaced in ``metadata``/``warnings`` so a partial or
    swapped list is never compared as if it were complete.
    Symlinks are not followed and reads are bounded by size and
    row count, enforced while parsing.
    """
    file_path = Path(path).expanduser()
    text = _decode_list_text(_read_list_bytes(file_path))
    suffix = file_path.suffix.lower()
    names: List[Any] = []
    blank_rows = 0
    fmt = "txt"
    metadata: Dict[str, Any] = {}
    warnings: List[str] = []

    def add_name(value: Any) -> None:
        if len(names) >= MAX_LIST_ROWS:
            raise ValueError(
                f"list file has more than {MAX_LIST_ROWS} rows"
            )
        names.append(value)

    if suffix == ".json":
        fmt = "json"
        try:
            data = json.loads(text)
        except (ValueError, RecursionError) as exc:
            raise ValueError(f"invalid JSON list file: {exc}") from exc
        if isinstance(data, dict):
            # The module 6 envelope is checked first: it also
            # carries the metadata that says whether the list is
            # partial/capped and which list it actually is. A
            # top-level followers/following key must not shadow it.
            envelope = None
            for section in ("observations", "data"):
                nested = data.get(section)
                if isinstance(nested, dict) and isinstance(
                    nested.get("usernames"), list
                ):
                    envelope = nested
                    break
            if envelope is not None:
                metadata = _list_metadata(envelope)
                data = envelope["usernames"]
            else:
                for key in ("followers", "following",
                            "usernames", "users"):
                    if isinstance(data.get(key), list):
                        if key in FOLLOW_LIST_KINDS:
                            metadata["list"] = key
                        metadata.update(
                            {k: v for k, v in
                             _list_metadata(data).items()
                             if k != "list"}
                        )
                        data = data[key]
                        break
        if not isinstance(data, list):
            raise ValueError(
                "JSON list file must contain a list of usernames "
                "(or an object with a followers/following/usernames list)"
            )
        if len(data) > MAX_LIST_ROWS:
            raise ValueError(
                f"list file has more than {MAX_LIST_ROWS} rows"
            )
        for entry in data:
            add_name(_json_entry_name(entry))
    elif suffix == ".csv":
        fmt = "csv"
        # Spreadsheet exports from many locales use ; or tab.
        first_line = next(
            (line for line in text.splitlines() if line.strip()), ""
        )
        delimiter = max(
            (",", ";", "\t"), key=first_line.count
        ) if any(d in first_line for d in (";", "\t")) else ","
        reader = csv.reader(io.StringIO(text), delimiter=delimiter)
        column = 0
        header_checked = False
        try:
            for row in reader:
                if not row or not any(cell.strip() for cell in row):
                    blank_rows += 1
                    continue
                if not header_checked:
                    header_checked = True
                    header = [
                        cell.strip().lower().lstrip("@")
                        .replace(" ", "_")
                        for cell in row
                    ]
                    for label in ("username", "user_name",
                                  "user", "name"):
                        if label in header:
                            column = header.index(label)
                            break
                    else:
                        add_name(
                            row[column] if column < len(row) else ""
                        )
                    continue
                add_name(row[column] if column < len(row) else "")
        except csv.Error as exc:
            raise ValueError(f"invalid CSV list file: {exc}") from exc
    else:
        for line in text.splitlines():
            if line.strip():
                add_name(line.split()[0].strip("\"'"))
            else:
                blank_rows += 1
    cleaned: List[str] = []
    invalid_reasons: Dict[str, int] = {}
    for item in names:
        if not isinstance(item, str):
            category = "not a username value"
            invalid_reasons[category] = (
                invalid_reasons.get(category, 0) + 1
            )
            continue
        valid, name, reasons = parse_profile_reference(item)
        if valid:
            cleaned.append(name.lower())
        else:
            category = _invalid_reason_category(reasons)
            invalid_reasons[category] = (
                invalid_reasons.get(category, 0) + 1
            )
    counts: Dict[str, int] = {}
    for name in cleaned:
        counts[name] = counts.get(name, 0) + 1
    duplicates = {
        name: count
        for name, count in sorted(counts.items()) if count > 1
    }
    if metadata.get("partial"):
        warnings.append(
            "this list stopped early and is partial"
        )
    if metadata.get("capped"):
        warnings.append(
            "collection stopped at the cap; the full list may "
            "contain more usernames"
        )
    declared = metadata.get("count")
    if isinstance(declared, int) and declared != len(names):
        warnings.append(
            f"the file declares {declared} entries but contains "
            f"{len(names)} rows"
        )
    reported = metadata.get("reported_count")
    if isinstance(reported, int) and reported > len(counts) \
            and not metadata.get("partial") \
            and not metadata.get("capped"):
        warnings.append(
            f"the profile reported {reported} entries but this "
            f"file holds {len(counts)} unique usernames"
        )
    return {
        "format": fmt,
        "usernames": dedupe_preserving_order(cleaned),
        "total_rows": len(names),
        "blank_rows": blank_rows,
        "valid_entries": len(cleaned),
        "unique_entries": len(counts),
        "duplicate_entries": sum(
            count - 1 for count in duplicates.values()
        ),
        "duplicates": duplicates,
        "invalid_entries": sum(invalid_reasons.values()),
        "invalid_reasons": dict(sorted(invalid_reasons.items())),
        "metadata": metadata,
        "warnings": warnings,
    }


def read_username_file(path: Path) -> List[str]:
    """Read usernames from a TXT (one per line), CSV or JSON file."""
    return read_username_file_detailed(path)["usernames"]


def _csv_safe(value: str) -> str:
    """Neutralize spreadsheet formula injection in a CSV cell."""
    stripped = value.lstrip(" \t")
    if stripped[:1] in ("=", "+", "-", "@", "|", "%") or value[:1] in (
        "\t", "\r", "\n",
    ):
        return "'" + value
    return value


def export_usernames(path: Path, usernames: Iterable[str], fmt: str) -> Path:
    """Export a username list as TXT, JSON or CSV (atomic write)."""
    names = dedupe_preserving_order(clean_usernames(usernames))
    fmt = fmt.lower().lstrip(".")
    if fmt not in ("txt", "json", "csv"):
        raise ValueError(f"unsupported export format: {fmt}")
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
            writer.writerow([_csv_safe(name)])
        content = buffer.getvalue()
    else:  # txt
        content = "\n".join(names) + ("\n" if names else "")
    return atomic_write_text(target, content)


def _meta_int(value: Any, maximum: int = MAX_CHECKPOINT_USERNAMES) -> int:
    """Bounded non-negative int from export metadata, else 0."""
    if isinstance(value, bool):
        return 0
    try:
        number = int(value)
    except (TypeError, ValueError, OverflowError):
        return 0
    return max(0, min(number, maximum))


def _meta_elapsed(value: Any) -> Optional[float]:
    """Finite non-negative elapsed seconds from metadata, else None."""
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(number) or number < 0:
        return None
    return round(number, 3)


def export_follow_list(
    folder: Path,
    kind: str,
    usernames: Iterable[str],
    metadata: Optional[Mapping[str, Any]] = None,
) -> List[Path]:
    """Export one module 6 list as an aligned TXT/JSON/CSV set.

    Existing files and symlinks are never overwritten: the whole
    set moves to ``<kind>_1.*``, ``<kind>_2.*`` and so on when any
    member of the base set already exists. TXT stays one username
    per line and CSV keeps its ``username`` column for module 9;
    JSON carries the standard report envelope with the complete
    list in ``observations.usernames`` (never truncated, so all
    three formats always hold the same usernames). If writing a
    member fails, the members already written by this call are
    removed so a partial set is never mistaken for an export.
    """
    if kind not in FOLLOW_LIST_KINDS:
        raise ValueError(f"unsupported follow list: {kind}")
    names = dedupe_preserving_order(clean_usernames(usernames))
    if len(names) > MAX_CHECKPOINT_USERNAMES:
        raise ValueError("follow list contains too many usernames")
    details = dict(metadata or {})
    valid_target, normalized_target, _ = validate_username(
        str(details.get("target") or "")
    )
    target = normalized_target.lower() if valid_target else ""
    partial = bool(details.get("partial"))
    capped = bool(details.get("capped"))
    cap_value = details.get("cap")
    cap = (
        _meta_int(cap_value)
        if isinstance(cap_value, int) and not isinstance(cap_value, bool)
        else None
    )
    reported_raw = details.get("reported_count")
    reported_count = (
        _meta_int(reported_raw, maximum=10 ** 12)
        if isinstance(reported_raw, int)
        and not isinstance(reported_raw, bool)
        and reported_raw >= 0
        else None
    )
    base = Path(folder)
    stem = kind
    for index in range(0, 10000):
        candidate = kind if index == 0 else f"{kind}_{index}"
        paths = [base / f"{candidate}.{fmt}" for fmt in ("txt", "json", "csv")]
        if all(not path.exists() and not path.is_symlink() for path in paths):
            stem = candidate
            break
    else:
        raise OSError(f"no free filename near {kind}.txt")
    observations: Dict[str, Any] = {
        "list": kind,
        "count": len(names),
        "usernames": names,
        "cap": cap,
        "partial": partial,
        "capped": capped,
        "reported_count": reported_count,
        "scanned": _meta_int(
            details.get("scanned"), maximum=10 ** 9
        ),
        "duplicates_removed": _meta_int(
            details.get("duplicates_removed"), maximum=10 ** 9
        ),
        "resumed_count": _meta_int(details.get("resumed_count")),
        "elapsed_seconds": _meta_elapsed(
            details.get("elapsed_seconds")
        ),
    }
    warnings: List[str] = []
    if partial:
        warnings.append("This list stopped early and is partial.")
    if capped:
        warnings.append(
            "Collection stopped at the cap; the full list may "
            "contain more usernames."
        )
    if (
        reported_count is not None
        and not capped
        and not partial
        and len(names) < reported_count
        and (cap is None or len(names) < cap)
    ):
        warnings.append(
            f"The profile reports {reported_count} {kind}, but "
            f"{len(names)} were collected; counts can change and "
            "some entries may not be visible to this account."
        )
    envelope = build_report_envelope(
        f"{kind.capitalize()} List",
        observations,
        target=f"@{target}" if target else "",
        source="logged-in Instagram session (authorized view)",
        warnings=warnings,
        limitations=(
            "Usernames are stored locally only; delete the export "
            "and any checkpoint when they are no longer needed.",
            "Only lists the logged-in account is authorized to view "
            "are collected.",
        ),
    )
    # The shared report envelope bounds nested lists for ordinary
    # reports; a follow-list export must carry every username so
    # JSON matches TXT/CSV and module 9 reads the same list.
    envelope["observations"]["usernames"] = names
    envelope["data"] = envelope["observations"]
    written: List[Path] = []
    try:
        written.append(
            export_usernames(base / f"{stem}.txt", names, "txt")
        )
        written.append(atomic_write_text(
            base / f"{stem}.json",
            render_json(
                f"{kind.capitalize()} List", observations, envelope
            ),
        ))
        written.append(
            export_usernames(base / f"{stem}.csv", names, "csv")
        )
    except BaseException:
        for path in written:
            try:
                if path.is_file() and not path.is_symlink():
                    path.unlink()
            except OSError:
                pass
        raise
    return written
