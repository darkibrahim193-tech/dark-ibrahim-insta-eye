"""Atomic file writes shared by reports, snapshots and exports.

Data is written to a temporary file in the same directory and then
renamed over the target, so a failure mid-write never destroys a
previously saved good file.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Iterable, List, Sequence, TypeVar

T = TypeVar("T")


def atomic_write_bytes(path: Path, data: bytes) -> Path:
    """Atomically write ``data`` to ``path``, creating parent dirs."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        dir=str(target.parent), prefix=target.name + ".", suffix=".tmp"
    )
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, target)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    return target


def atomic_write_text(path: Path, text: str) -> Path:
    """Atomically write UTF-8 ``text`` to ``path``."""
    return atomic_write_bytes(Path(path), text.encode("utf-8"))


def dedupe_preserving_order(items: Iterable[T]) -> List[T]:
    """Return items with duplicates removed, first occurrence kept."""
    seen = set()
    result: List[T] = []
    for item in items:
        key = item.lower() if isinstance(item, str) else item
        if key in seen:
            continue
        seen.add(key)
        result.append(item)
    return result


def write_lines(path: Path, lines: Sequence[str]) -> Path:
    """Atomically write one entry per line (with a trailing newline)."""
    text = "\n".join(lines)
    if text:
        text += "\n"
    return atomic_write_text(Path(path), text)
