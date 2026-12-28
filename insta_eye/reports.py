# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Professional TXT / JSON / CSV / HTML reporting.

Reports are timestamped, written atomically under the configured
report directory, and searchable through the report history. HTML
output is self-contained with dark cyber styling and every value is
HTML-escaped.
"""

from __future__ import annotations

import csv
import hashlib
import html
import io
import json
import os
import re
import stat as stat_module
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple

from . import __author__, __version__
from .ownership import COPYRIGHT_NOTICE, LICENSE_NAME, OWNER
from .storage import atomic_write_text
from .validation import confined_path, validate_username

REPORT_FORMATS = ("txt", "json", "csv", "html")

REPORT_SCHEMA_VERSION = 1
DEFAULT_LIMITATIONS = (
    "Only publicly available or operator-authorized information "
    "is reported; unavailable fields are listed, never invented.",
)


def timestamp_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _safe_text(value: Any) -> str:
    """Render any value as text without ever raising."""
    if value is None:
        return ""
    if isinstance(value, (bytes, bytearray)):
        return bytes(value).decode("utf-8", errors="replace")
    try:
        return str(value)
    except Exception:  # noqa: BLE001 - hostile/broken __str__
        return ""


_MAX_DEPTH = 12


def _json_safe(value: Any, _depth: int = 0) -> Any:
    """Recursively convert to JSON-serializable data.

    Dict keys become strings, tuples/sets become lists, bytes are
    decoded as UTF-8, and anything else falls back to safe text,
    so an export can never crash on an unusual value. Unicode is
    preserved as-is.
    """
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if _depth >= _MAX_DEPTH:
        return "[nested data omitted]"
    if isinstance(value, dict):
        return {
            _safe_text(k): _json_safe(v, _depth + 1)
            for k, v in list(value.items())[:1000]
        }
    if isinstance(value, (list, tuple)):
        return [_json_safe(item, _depth + 1) for item in value[:1000]]
    if isinstance(value, (set, frozenset)):
        return sorted(
            (_json_safe(item, _depth + 1) for item in list(value)[:1000]),
            key=_safe_text,
        )
    return _safe_text(value)


def _flatten(
    data: Any, prefix: str = "", _depth: int = 0
) -> List[tuple[str, str]]:
    rows: List[tuple[str, str]] = []
    if _depth >= _MAX_DEPTH:
        return [(prefix, "[nested data omitted]")]
    if isinstance(data, dict):
        for key in sorted(data, key=_safe_text)[:1000]:
            label = f"{prefix}.{_safe_text(key)}" if prefix else _safe_text(key)
            rows.extend(_flatten(data[key], label, _depth + 1))
    elif isinstance(data, (list, tuple)):
        if not data:
            rows.append((prefix, ""))
        for index, item in enumerate(data[:1000]):
            rows.extend(_flatten(item, f"{prefix}[{index}]", _depth + 1))
    else:
        rows.append((prefix, _safe_text(data)))
    return rows


def _unavailable_summary(data: Mapping[str, Any]) -> Dict[str, str]:
    """Unavailable/restricted fields recorded inside report data."""
    summary: Dict[str, str] = {}
    raw = data.get("unavailable_fields")
    if isinstance(raw, Mapping):
        summary.update({_safe_text(k): _safe_text(v) for k, v in raw.items()})
    profile = data.get("profile")
    if isinstance(profile, Mapping):
        nested = profile.get("unavailable_fields")
        if isinstance(nested, Mapping):
            summary.update(
                {_safe_text(k): _safe_text(v) for k, v in nested.items()}
            )
    fields = data.get("fields")
    if isinstance(fields, Mapping):
        for name, meta in fields.items():
            if isinstance(meta, Mapping) and meta.get("availability") in (
                "restricted", "unavailable",
            ):
                summary.setdefault(
                    _safe_text(name), _safe_text(meta.get("availability"))
                )
    return summary


def build_report_envelope(
    title: str,
    data: Mapping[str, Any],
    target: str = "",
    source: str = "public profile",
    warnings: Iterable[str] = (),
    limitations: Iterable[str] = DEFAULT_LIMITATIONS,
    conclusions: Iterable[str] = (),
) -> Dict[str, Any]:
    """Consistent report schema (additive; ``data`` key preserved).

    Observations (the collected ``data``) are kept separate from
    conclusions, which stay empty unless a caller supplies
    explainable ones. Unavailable information is listed
    explicitly; credentials/session secrets are never included
    because callers only pass analysis results.
    """
    observations = _json_safe(dict(data))
    return {
        "schema_version": REPORT_SCHEMA_VERSION,
        "tool": "DARK IBRAHIM INSTA EYE",
        "version": __version__,
        "developer": __author__,
        "copyright": COPYRIGHT_NOTICE,
        "license": LICENSE_NAME,
        "ownership": {
            "owner": OWNER,
            "copyright": COPYRIGHT_NOTICE,
            "license": LICENSE_NAME,
        },
        "title": title,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "target": target,
        "source": source,
        "unavailable": _unavailable_summary(data),
        "warnings": [_safe_text(item) for item in warnings],
        "limitations": [_safe_text(item) for item in limitations],
        "observations": observations,
        "conclusions": [_safe_text(item) for item in conclusions],
        # Backward-compatible alias used by earlier report readers.
        "data": observations,
    }


def _envelope_lines(envelope: Mapping[str, Any]) -> List[str]:
    lines = [
        f"Target: {envelope.get('target') or 'n/a'}",
        f"Source: {envelope.get('source') or 'n/a'}",
    ]
    unavailable = envelope.get("unavailable") or {}
    if unavailable:
        lines.append(
            "Unavailable: "
            + ", ".join(
                f"{key} ({value})"
                for key, value in sorted(unavailable.items())
            )
        )
    for warning in envelope.get("warnings") or []:
        lines.append(f"Warning: {warning}")
    for limitation in envelope.get("limitations") or []:
        lines.append(f"Limitation: {limitation}")
    return lines


def render_txt(
    title: str,
    data: Dict[str, Any],
    envelope: Optional[Mapping[str, Any]] = None,
) -> str:
    lines = [
        f"DARK IBRAHIM INSTA EYE v{__version__} - {title}",
        f"Developer: {__author__}",
        "Generated: "
        + str(
            (envelope or {}).get("generated_at")
            or datetime.now(timezone.utc).isoformat()
        ),
    ]
    if envelope is not None:
        lines.extend(_envelope_lines(envelope))
    lines.append("=" * 60)
    lines.append("Observations:")
    for key, value in _flatten(data):
        lines.append(f"{key}: {value}")
    conclusions = (envelope or {}).get("conclusions") or []
    if conclusions:
        lines.append("Conclusions:")
        lines.extend(f"- {item}" for item in conclusions)
    lines.append("=" * 60)
    lines.append(COPYRIGHT_NOTICE)
    return "\n".join(lines) + "\n"


def render_json(
    title: str,
    data: Dict[str, Any],
    envelope: Optional[Mapping[str, Any]] = None,
) -> str:
    payload = dict(envelope) if envelope is not None else build_report_envelope(
        title, data
    )
    return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"


def _csv_safe(value: str) -> str:
    """Neutralize spreadsheet formula injection in exported cells.

    Leading spaces/tabs are skipped for the check because some
    spreadsheet apps trim them before evaluating a formula.
    """
    stripped = value.lstrip(" \t")
    if stripped[:1] in ("=", "+", "-", "@", "|", "%") or value[:1] in (
        "\t", "\r", "\n",
    ):
        return "'" + value
    return value


def render_csv(
    title: str,
    data: Dict[str, Any],
    envelope: Optional[Mapping[str, Any]] = None,
) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["field", "value"])
    if envelope is not None:
        meta = {
            "report.title": title,
            "report.generated_at": _safe_text(envelope.get("generated_at")),
            "report.target": _safe_text(envelope.get("target")),
            "report.source": _safe_text(envelope.get("source")),
            "report.unavailable": ", ".join(
                sorted((envelope.get("unavailable") or {}).keys())
            ),
            "report.warnings": "; ".join(envelope.get("warnings") or []),
            "report.limitations": "; ".join(
                envelope.get("limitations") or []
            ),
            "report.copyright": COPYRIGHT_NOTICE,
            "report.license": LICENSE_NAME,
        }
        for key, value in meta.items():
            writer.writerow([_csv_safe(key), _csv_safe(value)])
    else:
        writer.writerow(["report.copyright", COPYRIGHT_NOTICE])
        writer.writerow(["report.license", LICENSE_NAME])
    for key, value in _flatten(data):
        writer.writerow([_csv_safe(key), _csv_safe(value)])
    return buffer.getvalue()


def render_html(
    title: str,
    data: Dict[str, Any],
    envelope: Optional[Mapping[str, Any]] = None,
) -> str:
    rows = "\n".join(
        "<tr><td>{}</td><td>{}</td></tr>".format(
            html.escape(key), html.escape(value)
        )
        for key, value in _flatten(data)
    )
    envelope_html = ""
    if envelope is not None:
        envelope_html = "<br>".join(
            html.escape(line) for line in _envelope_lines(envelope)
        )
        conclusions = envelope.get("conclusions") or []
        if conclusions:
            envelope_html += "<br>Conclusions: " + html.escape(
                "; ".join(conclusions)
            )
    safe_title = html.escape(title)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="author" content="DARK IBRAHIM">
<meta name="copyright" content="{COPYRIGHT_NOTICE}">
<title>{safe_title} - DARK IBRAHIM INSTA EYE</title>
<style>
body {{ background:#05070d; color:#e6f1ff; font-family:monospace; margin:24px; }}
h1 {{ color:#00e5ff; font-size:20px; }}
.meta {{ color:#8be9fd; margin-bottom:16px; }}
table {{ border-collapse:collapse; width:100%; }}
td {{ border:1px solid #123; padding:6px 10px; vertical-align:top;
      word-break:break-word; }}
td:first-child {{ color:#ff5252; width:34%; }}
tr:nth-child(even) td {{ background:#0a0f1c; }}
footer {{ color:#7f8c9b; margin-top:18px; font-size:12px; }}
</style>
</head>
<body>
<h1>DARK IBRAHIM INSTA EYE v{__version__}</h1>
<div class="meta">{safe_title} | Developer: {html.escape(__author__)} |
Generated: {datetime.now(timezone.utc).isoformat()}<br>{envelope_html}</div>
<table>
{rows}
</table>
<footer>Authorized use only - public profiles or accounts you are
authorized to access.<br>{COPYRIGHT_NOTICE}</footer>
</body>
</html>
"""


_RENDERERS = {
    "txt": render_txt,
    "json": render_json,
    "csv": render_csv,
    "html": render_html,
}


_REPORT_FOLDER_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")


def generate_report(
    report_dir: Path,
    username: str,
    title: str,
    data: Mapping[str, Any],
    formats: Iterable[str] = ("txt", "json"),
    timestamp: Optional[str] = None,
    source: str = "public profile",
    warnings: Iterable[str] = (),
    limitations: Iterable[str] = DEFAULT_LIMITATIONS,
    conclusions: Iterable[str] = (),
    target: Optional[str] = None,
    folder_name: Optional[str] = None,
) -> List[Path]:
    """Generate timestamped report files for a user; returns the paths.

    Every format carries the same envelope (target, source,
    unavailable fields, warnings, limitations) around the
    observations in ``data``.

    Reports that are not about an account (module 12 pasted
    public text) pass ``folder_name`` (a plain lowercase slug
    such as ``"pasted-text"``) and an honest ``target`` label;
    no username is invented for them and ``username`` may then
    be empty. Account reports keep the exact previous layout:
    ``<username>/reports/<username>-<title>-<stamp>.<fmt>`` with
    envelope target ``@<username>``.
    """
    if folder_name is not None:
        name = folder_name.strip().lower()
        if not _REPORT_FOLDER_RE.match(name):
            raise ValueError(f"invalid report folder name: {folder_name!r}")
    else:
        valid, name, reasons = validate_username(username)
        if not valid:
            raise ValueError("invalid username: " + "; ".join(reasons))
        name = name.lower()
    stamp = timestamp or timestamp_now()
    slug = "".join(ch if ch.isalnum() else "-" for ch in title.lower()).strip("-") or "report"
    folder = confined_path(Path(report_dir), name, "reports")
    folder.mkdir(parents=True, exist_ok=True)
    envelope = build_report_envelope(
        title,
        data,
        target=target if target is not None else f"@{name}",
        source=source,
        warnings=warnings,
        limitations=limitations,
        conclusions=conclusions,
    )
    paths: List[Path] = []
    for fmt in formats:
        fmt = fmt.lower().lstrip(".")
        if fmt not in _RENDERERS:
            raise ValueError(f"unsupported report format: {fmt}")
        path = folder / f"{name}-{slug}-{stamp}.{fmt}"
        counter = 1
        while path.exists():
            counter += 1
            path = folder / f"{name}-{slug}-{stamp}-{counter}.{fmt}"
        atomic_write_text(
            path, _RENDERERS[fmt](title, dict(data), envelope)
        )
        paths.append(path)
    return paths


# Module 5 contact exports live in the per-user folder (not the
# reports subfolder). The current name is public_contacts.*; the
# legacy emails_phones.txt from earlier versions stays readable in
# report history/search and is never renamed or deleted.
_CONTACT_FILE_RE = re.compile(
    r"^(?:public_contacts|emails_phones)(?:_\d+)?\.(?:txt|json|csv)$",
    re.IGNORECASE,
)


def _is_contact_file(path: Path) -> bool:
    return bool(_CONTACT_FILE_RE.match(path.name))


_SCAN_LIMIT = 10000
_MAX_SEARCH_BYTES = 5 * 1024 * 1024


def _scan_reports(
    report_dir: Path,
) -> Tuple[List[Path], bool, str]:
    """Bounded, symlink-safe scan of the generated report layout.

    Only files this tool actually generates are reports:
    ``<owner>/reports/<file>.txt|json|csv|html`` and module 5
    contact exports ``<owner>/public_contacts.*`` (plus legacy
    ``emails_phones.*``). Files nested deeper, sitting directly
    in the report folder, or inside an unrelated folder that
    merely happens to be named ``reports`` are never listed or
    searched, so a session/log file can never enter history.
    Returns ``(files, truncated, base_status)``; ``truncated``
    is True when the entry cap stopped the scan early, so counts
    are never presented as complete when they are not.
    """
    base = Path(report_dir).expanduser()
    try:
        base_stat = base.stat()
    except FileNotFoundError:
        return [], False, "missing"
    except OSError:
        return [], False, "unreadable"
    if not stat_module.S_ISDIR(base_stat.st_mode):
        return [], False, "not_directory"
    files: List[Tuple[float, str, Path]] = []
    truncated = False
    # Stack of (folder, depth below base). Depth is capped by the
    # layout itself: owner folders (1) and their reports (2).
    stack: List[Tuple[Path, int]] = [(base, 0)]
    scanned = 0
    while stack and scanned < 10000:
        folder, depth = stack.pop()
        try:
            iterator = os.scandir(folder)
        except OSError:
            continue
        with iterator:
            for entry in iterator:
                if scanned >= 10000:
                    truncated = True
                    break
                scanned += 1
                try:
                    if entry.is_symlink():
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        if depth < 2:
                            stack.append((Path(entry.path), depth + 1))
                        continue
                    if not entry.is_file(follow_symlinks=False):
                        continue
                except OSError:
                    continue
                path = Path(entry.path)
                relative = path.relative_to(base)
                parts = relative.parts
                is_report = (
                    len(parts) == 3
                    and parts[1].lower() == "reports"
                    and path.suffix.lower().lstrip(".") in REPORT_FORMATS
                )
                is_contact = len(parts) == 2 and _is_contact_file(path)
                if not (is_report or is_contact):
                    continue
                try:
                    mtime = entry.stat(follow_symlinks=False).st_mtime
                except OSError:
                    mtime = 0.0
                files.append((mtime, str(path), path))
    if stack and scanned >= 10000:
        truncated = True
    # Newest first; path breaks ties deterministically so equal
    # timestamps never shuffle between runs.
    files.sort(key=lambda item: (-item[0], item[1]))
    return [path for _mtime, _name, path in files], truncated, "ok"


def list_reports(report_dir: Path) -> List[Path]:
    """All report files under the report directory, newest first.

    Includes timestamped reports in per-user ``reports`` folders
    and module 5 contact exports (``public_contacts.*`` plus the
    legacy ``emails_phones.txt``) in per-user folders.
    """
    files, _truncated, _status = _scan_reports(report_dir)
    return files


def _search_fold(text: str) -> str:
    """Fold text for search: NFC, casefold, ASCII digits.

    Digits from any script (for example a Bengali phone
    keyboard) fold to ASCII, composed/decomposed accents match,
    and casefold handles characters plain lowercasing misses.
    The keyword is always literal text, never a pattern.
    """
    folded = unicodedata.normalize("NFC", text).casefold()
    chars = []
    for char in folded:
        decimal = unicodedata.decimal(char, None)
        chars.append(str(decimal) if decimal is not None else char)
    return "".join(chars)


_UNICODE_ESCAPE_RE = re.compile(r"\\u([0-9a-fA-F]{4})")


def _content_variants(text: str) -> List[str]:
    """Searchable forms of report content.

    HTML reports store ``&`` as ``&amp;`` and older JSON may
    store non-ASCII as ``\\uXXXX`` escapes; searching the decoded
    form as well keeps plain keywords matching what the reader
    sees in the report.
    """
    variants = [text]
    unescaped = html.unescape(text)
    if unescaped != text:
        variants.append(unescaped)
    if "\\u" in text:
        decoded = _UNICODE_ESCAPE_RE.sub(
            lambda match: chr(int(match.group(1), 16)), text
        )
        if decoded != text:
            variants.append(decoded)
    return variants


def _read_bounded_text(path: Path, limit: int) -> Optional[str]:
    """Read a regular file without following symlinks.

    Returns None when the file is oversized, not a regular
    file, or unreadable; the size is checked from the opened
    descriptor so a swapped/growing file cannot bypass it.
    """
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    except OSError:
        return None
    try:
        info = os.fstat(fd)
        if not stat_module.S_ISREG(info.st_mode):
            return None
        if info.st_size > limit:
            return None
        chunks = []
        remaining = limit + 1
        while remaining > 0:
            chunk = os.read(fd, min(65536, remaining))
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        data = b"".join(chunks)
        if len(data) > limit:
            return None
        return data.decode("utf-8", errors="ignore")
    except OSError:
        return None
    finally:
        os.close(fd)


def search_reports_detailed(
    report_dir: Path,
    keyword: str,
    files: Optional[List[Path]] = None,
) -> Dict[str, Any]:
    """Search filenames, owner folders and text content.

    Returns matches plus ``content_skipped``: how many reports
    were too large (or unreadable) for their content to be
    searched, so a no-match result is never overstated.
    """
    base = Path(report_dir).expanduser()
    candidates = files if files is not None else list_reports(base)
    needle = _search_fold(keyword.strip())
    if not needle:
        return {"matches": list(candidates), "content_skipped": 0}
    matches: List[Path] = []
    content_skipped = 0
    for path in candidates:
        try:
            relative = str(path.relative_to(base))
        except ValueError:
            relative = path.name
        if needle in _search_fold(relative):
            matches.append(path)
            continue
        content = _read_bounded_text(path, _MAX_SEARCH_BYTES)
        if content is None:
            content_skipped += 1
            continue
        if any(
            needle in _search_fold(variant)
            for variant in _content_variants(content)
        ):
            matches.append(path)
    return {"matches": matches, "content_skipped": content_skipped}


def search_reports(report_dir: Path, keyword: str) -> List[Path]:
    """Search report filenames and text content for a keyword."""
    return search_reports_detailed(report_dir, keyword)["matches"]


_REPORT_NAME_RE = re.compile(
    r"^(?P<username>.+?)-(?P<slug>.+)-(?P<stamp>\d{8}T\d{6}Z)"
    r"(?:-\d+)?\.(?P<fmt>txt|json|csv|html)$"
)

_MAX_RECORD_BYTES = 5 * 1024 * 1024


# Availability values shown for local reports. ``legacy`` means
# the report predates availability metadata (or is not JSON), so
# no availability was recorded; it is never presented as complete.
AVAILABILITY_VALUES = ("has_unavailable", "complete", "legacy")


def _reject_json_constant(value: str) -> Any:
    raise ValueError(f"invalid JSON constant: {value}")


def _report_availability(path: Path) -> Tuple[str, bool]:
    """Availability status recorded in a JSON report, if readable.

    Returns ``(availability, readable)`` where availability is
    ``has_unavailable``, ``complete`` or ``legacy`` (no recorded
    availability metadata). A JSON report that cannot be parsed
    is reported unreadable so listings can skip it with a count
    instead of guessing. Only the local file is read; nothing is
    transmitted anywhere.
    """
    if path.suffix.lower() != ".json":
        return "legacy", True
    try:
        if path.stat().st_size > _MAX_RECORD_BYTES:
            # Too large to verify within the bounded scan; the
            # file still lists, with no recorded availability.
            return "legacy", True
        text = _read_bounded_text(path, _MAX_RECORD_BYTES)
        if text is None:
            return "legacy", False
        payload = json.loads(
            text, parse_constant=_reject_json_constant
        )
    except (OSError, ValueError, RecursionError):
        return "legacy", False
    if not isinstance(payload, dict):
        return "legacy", False
    unavailable = payload.get("unavailable")
    recorded = isinstance(unavailable, (dict, list, str))
    if recorded and unavailable:
        return "has_unavailable", True
    # An empty envelope field never overrides unavailable fields
    # recorded inside the observations themselves.
    for container in (payload.get("data"), payload.get("observations")):
        if isinstance(container, dict) and _unavailable_summary(container):
            return "has_unavailable", True
    if recorded:
        return "complete", True
    return "legacy", True


def _valid_stamp(stamp: str) -> str:
    """Filename timestamp only when it is a real UTC date/time."""
    try:
        datetime.strptime(stamp, "%Y%m%dT%H%M%SZ")
    except ValueError:
        return ""
    return stamp


def report_inventory(report_dir: Path) -> Dict[str, Any]:
    """Structured local report inventory plus a skipped count.

    Built from the existing bounded, symlink-safe scan; no
    database and no transmission of local data. Unreadable
    (corrupted) JSON reports are skipped and counted, never
    guessed at; symlinked files never enter the scan at all.
    ``truncated`` reports when the scan cap stopped early and
    ``base_status`` distinguishes a missing folder from one
    that exists but cannot be read as a directory.
    """
    base = Path(report_dir).expanduser()
    files, truncated, base_status = _scan_reports(base)
    records: List[Dict[str, Any]] = []
    skipped = 0
    for path in files:
        availability, readable = _report_availability(path)
        if not readable:
            skipped += 1
            continue
        match = _REPORT_NAME_RE.match(path.name)
        try:
            stat = path.stat()
            size = stat.st_size
            modified = datetime.fromtimestamp(
                stat.st_mtime, tz=timezone.utc
            ).isoformat()
        except (OSError, OverflowError, ValueError):
            size, modified = 0, ""
        contact_file = _is_contact_file(path) and len(
            path.relative_to(base).parts
        ) == 2
        # The owner folder is authoritative: usernames may
        # contain hyphens, so the owner is never guessed by
        # splitting the filename. Module 12 pasted-text reports
        # keep their honest label, never a fabricated handle.
        owner = path.relative_to(base).parts[0]
        pasted_text = owner.lower() == "pasted-text"
        if contact_file:
            report_type = "public-contacts"
        elif match:
            slug = match.group("slug")
            prefix = f"{owner}-"
            if path.name.lower().startswith(prefix.lower()):
                rest = path.name[len(prefix):]
                slug = re.sub(
                    r"-\d{8}T\d{6}Z(?:-\d+)?\.[^.]+$", "", rest
                )
            report_type = slug
        else:
            report_type = path.stem
        records.append({
            "path": str(path),
            "username": "pasted-text" if pasted_text else owner,
            "report_type": report_type,
            "format": path.suffix.lower().lstrip("."),
            "captured_at": (
                _valid_stamp(match.group("stamp")) if match else ""
            ),
            "modified_at": modified,
            "size_bytes": size,
            "availability": availability,
        })
    return {
        "records": records,
        "skipped": skipped,
        "truncated": truncated,
        "base_status": base_status,
        "scan_limit": _SCAN_LIMIT,
    }


def report_records(report_dir: Path) -> List[Dict[str, Any]]:
    """Readable local report records, newest first."""
    return report_inventory(report_dir)["records"]


def _content_digest(path: Path) -> Optional[str]:
    text = _read_bounded_text(path, _MAX_RECORD_BYTES)
    if text is None:
        return None
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _normalize_type_filter(value: str) -> str:
    return re.sub(r"[\s_]+", "-", value.strip().lower()).strip("-")


def filter_reports_detailed(
    report_dir: Path,
    username: str = "",
    report_type: str = "",
    fmt: str = "",
    keyword: str = "",
    availability: str = "",
    sort: str = "newest",
    duplicates_only: bool = False,
    inventory: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Filter local report records with honest scan accounting.

    One inventory scan serves every criterion (keyword search
    reuses the scanned file list instead of rescanning).
    ``content_skipped`` counts reports whose content was too
    large to search and ``duplicates_unchecked`` counts reports
    too large to hash; neither is silently treated as a
    no-match or a non-duplicate.
    """
    base = Path(report_dir).expanduser()
    inv = inventory if inventory is not None else report_inventory(base)
    records = list(inv["records"])
    content_skipped = 0
    duplicates_unchecked = 0
    if username:
        wanted = username.strip().lstrip("@").lower()
        records = [
            r for r in records
            if _safe_text(r["username"]).lower() == wanted
        ]
    if report_type:
        wanted_type = _normalize_type_filter(report_type)
        records = [
            r for r in records
            if wanted_type in _normalize_type_filter(
                _safe_text(r["report_type"])
            )
        ]
    if fmt:
        wanted_fmt = fmt.strip().lower().lstrip(".")
        records = [r for r in records if r["format"] == wanted_fmt]
    if availability:
        wanted_availability = availability.strip().lower()
        if wanted_availability == "unknown":
            wanted_availability = "legacy"
        records = [
            r for r in records
            if r["availability"] == wanted_availability
        ]
    if keyword.strip():
        detail = search_reports_detailed(
            base, keyword,
            files=[Path(r["path"]) for r in records],
        )
        matched = {str(path) for path in detail["matches"]}
        content_skipped = detail["content_skipped"]
        records = [r for r in records if r["path"] in matched]
    if duplicates_only:
        digests: Dict[Tuple[str, str], int] = {}
        record_digests: List[Optional[Tuple[str, str]]] = []
        for record in records:
            digest = _content_digest(Path(record["path"]))
            if digest is None:
                duplicates_unchecked += 1
            key = (record["format"], digest) if digest else None
            record_digests.append(key)
            if key is not None:
                digests[key] = digests.get(key, 0) + 1
        records = [
            record
            for record, key in zip(records, record_digests)
            if key is not None and digests.get(key, 0) > 1
        ]
    # Path first, then time: equal timestamps keep the same
    # deterministic order as the plain listing in both sorts.
    records.sort(key=lambda r: r["path"])
    records.sort(
        key=lambda r: r["modified_at"], reverse=(sort != "oldest")
    )
    return {
        "records": records,
        "skipped": inv.get("skipped", 0),
        "truncated": inv.get("truncated", False),
        "base_status": inv.get("base_status", "ok"),
        "content_skipped": content_skipped,
        "duplicates_unchecked": duplicates_unchecked,
    }


def filter_reports(
    report_dir: Path,
    username: str = "",
    report_type: str = "",
    fmt: str = "",
    keyword: str = "",
    availability: str = "",
    sort: str = "newest",
    duplicates_only: bool = False,
) -> List[Dict[str, Any]]:
    """Filter local report records; all criteria are optional.

    ``availability`` is ``has_unavailable``, ``complete`` or
    ``legacy`` (``unknown`` is accepted as the older name for
    ``legacy``). ``duplicates_only`` keeps records whose file
    content hash matches another record (same format). Sorting is
    by modification time, newest first unless ``sort="oldest"``.
    """
    return filter_reports_detailed(
        report_dir,
        username=username,
        report_type=report_type,
        fmt=fmt,
        keyword=keyword,
        availability=availability,
        sort=sort,
        duplicates_only=duplicates_only,
    )["records"]


def report_owner_label(username: Any) -> str:
    """Display label for a report record's owner.

    Account reports show ``@username``; module 12 pasted-text
    reports show their plain ``pasted-text`` label, never a
    fabricated account handle.
    """
    name = _safe_text(username)
    return name if name == "pasted-text" else f"@{name}"


def listing_payload(
    records: List[Dict[str, Any]],
    criteria: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Metadata-only payload for an exported report listing.

    Carries exactly the metadata the listing already shows
    (username, type, format, availability, dates, size, path);
    report contents are never included.
    """
    return {
        "count": len(records),
        "criteria": dict(criteria or {}),
        "reports": [
            {
                "username": record.get("username", ""),
                "report_type": record.get("report_type", ""),
                "format": record.get("format", ""),
                "availability": record.get("availability", "legacy"),
                "captured_at": record.get("captured_at", ""),
                "modified_at": record.get("modified_at", ""),
                "size_bytes": record.get("size_bytes", 0),
                "path": record.get("path", ""),
            }
            for record in records
        ],
    }


_LISTING_CONTROL_RE = re.compile(
    r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)"
    r"|[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069\ufeff]"
)


def _listing_safe(value: Any) -> str:
    """One-line listing text: no escapes, no forged lines.

    Filenames and search criteria are operator/filesystem
    controlled; control characters become spaces so an exported
    listing can never contain terminal escapes or fake entries.
    """
    return _LISTING_CONTROL_RE.sub(" ", _safe_text(value))


def render_listing_txt(
    records: List[Dict[str, Any]],
    criteria: Optional[Mapping[str, Any]] = None,
) -> str:
    """Readable plain-text report listing (metadata only)."""
    lines = [
        f"DARK IBRAHIM INSTA EYE v{__version__} - Report listing",
        f"Developer: {__author__}",
        "Generated: " + datetime.now(timezone.utc).isoformat(),
        f"Reports: {len(records)}",
    ]
    shown_criteria = {
        key: value for key, value in dict(criteria or {}).items()
        if value not in ("", None, False)
    }
    if shown_criteria:
        lines.append(
            "Criteria: "
            + ", ".join(
                f"{_listing_safe(key)}={_listing_safe(value)}"
                for key, value in sorted(shown_criteria.items())
            )
        )
    lines.append("=" * 60)
    for index, record in enumerate(records, start=1):
        lines.append(
            f"{index}. {_listing_safe(report_owner_label(record.get('username', '')))} "
            f"{_listing_safe(record.get('report_type', ''))} "
            f".{_listing_safe(record.get('format', ''))} "
            f"[{_listing_safe(record.get('availability', 'legacy'))}] "
            f"{_listing_safe(record.get('modified_at', ''))} "
            f"({record.get('size_bytes', 0)} bytes)"
        )
        lines.append(f"   {_listing_safe(record.get('path', ''))}")
    lines.append(
        "Availability 'legacy' means the report was created "
        "before availability metadata was recorded."
    )
    return "\n".join(lines) + "\n"
