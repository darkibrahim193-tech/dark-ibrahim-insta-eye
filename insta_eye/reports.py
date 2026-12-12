"""Professional TXT / JSON / CSV / HTML reporting.

Reports are timestamped, written atomically under the configured
report directory, and searchable through the report history. HTML
output is self-contained with dark cyber styling and every value is
HTML-escaped.
"""

from __future__ import annotations

import csv
import html
import io
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from . import __author__, __version__
from .storage import atomic_write_text
from .validation import confined_path, validate_username

REPORT_FORMATS = ("txt", "json", "csv", "html")


def timestamp_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _flatten(data: Any, prefix: str = "") -> List[tuple[str, str]]:
    rows: List[tuple[str, str]] = []
    if isinstance(data, dict):
        for key in sorted(data, key=str):
            label = f"{prefix}.{key}" if prefix else str(key)
            rows.extend(_flatten(data[key], label))
    elif isinstance(data, (list, tuple)):
        if not data:
            rows.append((prefix, ""))
        for index, item in enumerate(data):
            rows.extend(_flatten(item, f"{prefix}[{index}]"))
    else:
        rows.append((prefix, "" if data is None else str(data)))
    return rows


def render_txt(title: str, data: Dict[str, Any]) -> str:
    lines = [
        f"DARK IBRAHIM INSTA EYE v{__version__} - {title}",
        f"Developer: {__author__}",
        f"Generated: {datetime.now(timezone.utc).isoformat()}",
        "=" * 60,
    ]
    for key, value in _flatten(data):
        lines.append(f"{key}: {value}")
    return "\n".join(lines) + "\n"


def render_json(title: str, data: Dict[str, Any]) -> str:
    payload = {
        "tool": "DARK IBRAHIM INSTA EYE",
        "version": __version__,
        "developer": __author__,
        "title": title,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "data": data,
    }
    return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"


def render_csv(title: str, data: Dict[str, Any]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["field", "value"])
    for key, value in _flatten(data):
        writer.writerow([key, value])
    return buffer.getvalue()


def render_html(title: str, data: Dict[str, Any]) -> str:
    rows = "\n".join(
        "<tr><td>{}</td><td>{}</td></tr>".format(
            html.escape(key), html.escape(value)
        )
        for key, value in _flatten(data)
    )
    safe_title = html.escape(title)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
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
Generated: {datetime.now(timezone.utc).isoformat()}</div>
<table>
{rows}
</table>
<footer>Authorized use only - public profiles or accounts you are
authorized to access.</footer>
</body>
</html>
"""


_RENDERERS = {
    "txt": render_txt,
    "json": render_json,
    "csv": render_csv,
    "html": render_html,
}


def generate_report(
    report_dir: Path,
    username: str,
    title: str,
    data: Dict[str, Any],
    formats: Iterable[str] = ("txt", "json"),
    timestamp: Optional[str] = None,
) -> List[Path]:
    """Generate timestamped report files for a user; returns the paths."""
    valid, name, reasons = validate_username(username)
    if not valid:
        raise ValueError("invalid username: " + "; ".join(reasons))
    stamp = timestamp or timestamp_now()
    slug = "".join(ch if ch.isalnum() else "-" for ch in title.lower()).strip("-")
    folder = confined_path(Path(report_dir), name.lower(), "reports")
    folder.mkdir(parents=True, exist_ok=True)
    paths: List[Path] = []
    for fmt in formats:
        fmt = fmt.lower().lstrip(".")
        if fmt not in _RENDERERS:
            raise ValueError(f"unsupported report format: {fmt}")
        path = folder / f"{name.lower()}-{slug}-{stamp}.{fmt}"
        atomic_write_text(path, _RENDERERS[fmt](title, data))
        paths.append(path)
    return paths


def list_reports(report_dir: Path) -> List[Path]:
    """All report files under the report directory, newest first."""
    base = Path(report_dir).expanduser()
    if not base.is_dir():
        return []
    files = [
        path
        for path in base.rglob("*")
        if path.is_file() and path.suffix.lower().lstrip(".") in REPORT_FORMATS
        and "reports" in path.parts
    ]
    return sorted(files, key=lambda p: p.stat().st_mtime, reverse=True)


def search_reports(report_dir: Path, keyword: str) -> List[Path]:
    """Search report filenames and text content for a keyword."""
    needle = keyword.strip().lower()
    if not needle:
        return list_reports(report_dir)
    matches: List[Path] = []
    for path in list_reports(report_dir):
        if needle in path.name.lower():
            matches.append(path)
            continue
        try:
            content = path.read_text(encoding="utf-8", errors="ignore").lower()
        except OSError:
            continue
        if needle in content:
            matches.append(path)
    return matches
