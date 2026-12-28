# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Atomic file writes shared by reports, snapshots and exports.

Data is written to a temporary file in the same directory and then
renamed over the target, so a failure mid-write never destroys a
previously saved good file.
"""

from __future__ import annotations

import errno
import hashlib
import heapq
import logging
import os
import re
import stat
import struct
import tempfile
import unicodedata
from pathlib import Path
from typing import (
    Any,
    Dict,
    Iterable,
    List,
    Optional,
    Sequence,
    Tuple,
    TypeVar,
)

T = TypeVar("T")

logger = logging.getLogger("insta_eye.storage")


def atomic_write_bytes(path: Path, data: bytes) -> Path:
    """Atomically write ``data`` to ``path``, creating parent dirs."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        existing_mode = target.stat().st_mode & 0o777
    except OSError:
        existing_mode = None
    fd, tmp_name = tempfile.mkstemp(
        dir=str(target.parent), prefix=target.name + ".", suffix=".tmp"
    )
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        if existing_mode is not None:
            try:
                # Preserve the owner's mode but never keep a file
                # world-readable/writable: reports and config can
                # hold personal data. New files stay 0o600 (mkstemp).
                os.chmod(tmp_name, existing_mode & 0o640)
            except OSError:
                logger.debug("could not preserve mode of %s", target)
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


_RESERVED_NAMES = frozenset(
    {"con", "prn", "aux", "nul"}
    | {f"com{i}" for i in range(1, 10)}
    | {f"lpt{i}" for i in range(1, 10)}
)
_UNSAFE_FILENAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]')


def safe_filename(raw: object, default: str = "download") -> str:
    """Normalize an untrusted external filename to one safe component.

    Directory parts, control characters and filesystem-hostile
    characters are removed; reserved device names, leading/trailing
    dots and spaces, and overlong names are handled. Unicode letters
    are preserved (NFC-normalized).
    """
    text = unicodedata.normalize("NFC", str(raw or ""))
    text = text.replace("\\", "/").rsplit("/", 1)[-1]
    text = _UNSAFE_FILENAME_CHARS.sub("_", text).strip(" .")
    if not text:
        return default
    stem, dot, suffix = text.rpartition(".")
    if not dot or not stem:
        stem, suffix = text, ""
    stem = stem.strip(" .") or default
    suffix = suffix.strip(" .")
    if stem.lower() in _RESERVED_NAMES:
        stem = stem + "_"
    if len(suffix) > 10:
        stem = stem + "." + suffix
        suffix = ""
    name = stem + ("." + suffix if suffix else "")
    if len(name.encode("utf-8")) > 180:
        budget = 180 - (len(suffix.encode("utf-8")) + 1 if suffix else 0)
        stem = stem.encode("utf-8")[:budget].decode("utf-8", "ignore")
        stem = stem.strip(" .") or default
        name = stem + ("." + suffix if suffix else "")
    return name


def unique_path(path: Path) -> Path:
    """First non-existing variant of ``path`` (``name_1.ext`` ...).

    Existing files and symlinks are never returned, so a download
    can never silently overwrite or follow them.
    """
    target = Path(path)
    if not target.exists() and not target.is_symlink():
        return target
    for index in range(1, 10000):
        candidate = target.with_name(
            f"{target.stem}_{index}{target.suffix}"
        )
        if not candidate.exists() and not candidate.is_symlink():
            return candidate
    raise OSError(f"no free filename near {target.name}")


def sha256_file(path: Path) -> str:
    """SHA-256 of a file, streamed in bounded chunks."""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def directory_snapshot(folder: Path) -> Dict[str, int]:
    """Map of filename -> size for regular files directly in folder."""
    result: Dict[str, int] = {}
    try:
        entries = list(Path(folder).iterdir())
    except OSError:
        return result
    for entry in entries:
        try:
            if entry.is_file() and not entry.is_symlink():
                result[entry.name] = entry.stat().st_size
        except OSError:
            continue
    return result


MEDIA_SUFFIXES = frozenset(
    {".jpg", ".jpeg", ".png", ".webp", ".gif", ".mp4", ".mov"}
)
# Hashing is streamed, but an unbounded file could still keep a
# phone busy for a long time; files past this size are reported
# unverified instead of being hashed during a resume scan.
MAX_VERIFY_BYTES = 512 * 1024 * 1024
MAX_SCAN_ENTRIES = 5000


def _media_signature_ok(suffix: str, head: bytes) -> bool:
    """True when ``head`` carries the signature for ``suffix``."""
    if suffix in (".jpg", ".jpeg"):
        return head.startswith(b"\xff\xd8\xff")
    if suffix == ".png":
        return head.startswith(b"\x89PNG\r\n\x1a\n")
    if suffix == ".gif":
        return head[:6] in (b"GIF87a", b"GIF89a")
    if suffix == ".webp":
        return head[:4] == b"RIFF" and head[8:12] == b"WEBP"
    if suffix == ".mp4":
        return len(head) >= 8 and head[4:8] == b"ftyp"
    if suffix == ".mov":
        # QuickTime files may open with a wide/mdat/moov box
        # instead of ftyp; the box walk proves the structure.
        return len(head) >= 8 and head[4:8] in (
            b"ftyp", b"wide", b"mdat", b"moov", b"free", b"skip",
        )
    return False


def inspect_png_structure(handle: Any, total: int) -> bool:
    """True when the PNG chunk walk reaches IEND (not truncated)."""
    handle.seek(8)
    for _ in range(10000):
        header = handle.read(8)
        if len(header) < 8:
            return False
        length = struct.unpack(">I", header[:4])[0]
        chunk_type = header[4:8]
        if length > total:
            return False
        if chunk_type == b"IEND":
            return length == 0
        handle.seek(length + 4, os.SEEK_CUR)  # data + CRC
        if handle.tell() > total:
            return False
    return False


def inspect_jpeg_structure(
    handle: Any, total: int
) -> Tuple[Optional[int], Optional[int], bool]:
    """Walk JPEG segments by seeking; return (width, height, complete).

    Segment payloads (EXIF/APPn can exceed any fixed head buffer)
    are skipped with ``seek`` so memory stays bounded. After SOS
    the entropy stream is scanned in chunks for the EOI marker,
    honouring ``FF00`` byte stuffing and restart markers.
    """
    width = height = None
    handle.seek(2)
    for _ in range(10000):
        byte = handle.read(1)
        if not byte:
            return width, height, False
        if byte != b"\xff":
            continue
        marker = handle.read(1)
        while marker == b"\xff":  # fill bytes
            marker = handle.read(1)
        if not marker:
            return width, height, False
        code = marker[0]
        if code == 0xD9:  # EOI
            return width, height, True
        if code == 0x01 or 0xD0 <= code <= 0xD8:
            continue  # standalone markers carry no length
        raw_length = handle.read(2)
        if len(raw_length) < 2:
            return width, height, False
        segment_length = struct.unpack(">H", raw_length)[0]
        if segment_length < 2:
            return width, height, False
        payload = segment_length - 2
        if code in (0xC0, 0xC1, 0xC2) and payload >= 5:
            sof = handle.read(5)
            if len(sof) < 5:
                return width, height, False
            height, width = struct.unpack(">HH", sof[1:5])
            handle.seek(payload - 5, os.SEEK_CUR)
        elif code == 0xDA:  # SOS: entropy data follows the header
            handle.seek(payload, os.SEEK_CUR)
            previous = b""
            while True:
                block = handle.read(65536)
                if not block:
                    return width, height, False
                data = previous + block
                index = 0
                while True:
                    found = data.find(b"\xff", index)
                    if found < 0 or found + 1 >= len(data):
                        previous = (
                            data[-1:] if data.endswith(b"\xff") else b""
                        )
                        break
                    following = data[found + 1]
                    if following == 0xD9:
                        return width, height, True
                    if following == 0x00 or 0xD0 <= following <= 0xD7 \
                            or following == 0xFF:
                        index = found + 1
                        continue
                    # Another marker inside entropy data: treat as
                    # end of scan; completeness not proven.
                    return width, height, False
        else:
            handle.seek(payload, os.SEEK_CUR)
        if handle.tell() > total:
            return width, height, False
    return width, height, False


def _inspect_mp4_structure(
    handle: Any, total: int, suffix: str
) -> bool:
    """True when the top-level box walk covers the whole file.

    Every box must fit inside the file, the walk must end exactly
    at EOF, and the movie (``moov``) and media data (``mdat``)
    boxes must both be present, so a transfer cut short before
    either one is reported incomplete instead of verified.
    """
    offset = 0
    seen = set()
    for _ in range(10000):
        if offset == total:
            break
        if offset + 8 > total:
            return False
        handle.seek(offset)
        header = handle.read(8)
        if len(header) < 8:
            return False
        size32 = struct.unpack(">I", header[:4])[0]
        box_type = header[4:8]
        header_len = 8
        if size32 == 1:  # 64-bit largesize follows
            raw = handle.read(8)
            if len(raw) < 8:
                return False
            size = struct.unpack(">Q", raw)[0]
            header_len = 16
        elif size32 == 0:  # box extends to end of file
            size = total - offset
        else:
            size = size32
        if size < header_len or offset + size > total:
            return False
        if offset == 0 and suffix == ".mp4" and box_type != b"ftyp":
            return False
        seen.add(box_type)
        offset += size
    return offset == total and b"moov" in seen and b"mdat" in seen


def _media_structure_ok(
    suffix: str, handle: Any, head: bytes, total: int
) -> bool:
    """True when the media container is structurally complete."""
    try:
        if suffix in (".jpg", ".jpeg"):
            width, height, complete = inspect_jpeg_structure(
                handle, total
            )
            return bool(complete and width and height)
        if suffix == ".png":
            if len(head) < 24:
                return False
            width, height = struct.unpack(">II", head[16:24])
            return bool(
                width and height
                and inspect_png_structure(handle, total)
            )
        if suffix == ".gif":
            if len(head) < 10:
                return False
            width, height = struct.unpack("<HH", head[6:10])
            if not width or not height:
                return False
            handle.seek(max(0, total - 16))
            return handle.read().rstrip(b"\r\n\t ").endswith(b"\x3b")
        if suffix == ".webp":
            if total < 12:
                return False
            handle.seek(4)
            raw = handle.read(4)
            if len(raw) < 4:
                return False
            riff_size = struct.unpack("<I", raw)[0]
            return 0 < riff_size + 8 <= total
        if suffix in (".mp4", ".mov"):
            return _inspect_mp4_structure(handle, total, suffix)
    except (OSError, struct.error):
        return False
    return False


def check_media_file(path: Path) -> Dict[str, Any]:
    """Integrity-check one media file without following symlinks.

    Verified means: regular file opened without following a link,
    non-empty, within the verify size bound, signature matches
    its extension, the container structure is complete (not a
    truncated transfer), and a SHA-256 was computed over the
    full contents without the file changing size mid-read.
    """
    entry = Path(path)
    check: Dict[str, Any] = {
        "name": entry.name, "size_bytes": 0, "sha256": "",
        "verified": False, "reason": "",
    }
    try:
        if entry.is_symlink():
            check["reason"] = "symlink not followed"
            return check
    except OSError:
        check["reason"] = "unreadable file"
        return check
    try:
        fd = os.open(
            entry, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
        )
    except OSError as exc:
        check["reason"] = (
            "symlink not followed"
            if exc.errno == errno.ELOOP else "unreadable file"
        )
        return check
    try:
        with os.fdopen(fd, "rb") as handle:
            info = os.fstat(handle.fileno())
            if not stat.S_ISREG(info.st_mode):
                check["reason"] = "not a regular file"
                return check
            size = info.st_size
            check["size_bytes"] = size
            if not size:
                check["reason"] = "empty file"
                return check
            if size > MAX_VERIFY_BYTES:
                check["reason"] = "too large to verify"
                return check
            head = handle.read(32)
            suffix = entry.suffix.lower()
            if not _media_signature_ok(suffix, head):
                check["reason"] = "media signature mismatch"
                return check
            if not _media_structure_ok(suffix, handle, head, size):
                check["reason"] = "incomplete media file"
                return check
            digest = hashlib.sha256()
            handle.seek(0)
            read_total = 0
            while True:
                chunk = handle.read(65536)
                if not chunk:
                    break
                read_total += len(chunk)
                if read_total > MAX_VERIFY_BYTES:
                    check["reason"] = "too large to verify"
                    return check
                digest.update(chunk)
            if read_total != size:
                check["reason"] = "file changed during verification"
                return check
            check["sha256"] = digest.hexdigest()
    except OSError:
        check["reason"] = "unreadable file"
        check["sha256"] = ""
        return check
    check["verified"] = True
    return check


def find_post_media(
    folder: Path,
    stems: Sequence[str] = (),
    tokens: Sequence[str] = (),
    max_entries: int = MAX_SCAN_ENTRIES,
) -> List[Dict[str, Any]]:
    """Integrity checks for existing media files of one post.

    A file matches when its stem equals one of ``stems`` (the
    Instaloader date-based filename) or carries only the numeric
    sidecar suffix (``<stem>_1``, ``<stem>_2``, ...), or when a
    token (the post shortcode, for filename patterns that include
    it) appears as a whole name component — a shortcode that is
    merely a substring of a longer name belongs to another post
    and never matches. Only known media suffixes are considered;
    caption/metadata sidecars never count as downloaded media.
    The scan is bounded in entries and memory, and symlinks are
    reported unverified, never followed. Existing files are only
    read, never changed.
    """
    clean_stems = list(dict.fromkeys(
        s for s in stems if s and 8 <= len(s) <= 255
    ))
    clean_tokens = list(dict.fromkeys(
        t for t in tokens if t and 5 <= len(t) <= 64
    ))
    if not clean_stems and not clean_tokens:
        return []
    stem_patterns = [
        re.compile(re.escape(wanted) + r"(?:_\d+)?\Z")
        for wanted in clean_stems
    ]
    token_patterns = [
        re.compile(
            r"(?<![A-Za-z0-9])" + re.escape(token)
            + r"(?![A-Za-z0-9])"
        )
        for token in clean_tokens
    ]
    checks: List[Dict[str, Any]] = []
    try:
        # nsmallest keeps the same deterministic first entries as
        # a full sort without holding a huge folder in memory.
        entries = heapq.nsmallest(
            max(0, max_entries), Path(folder).iterdir()
        )
    except OSError:
        return checks
    for entry in entries:
        if entry.suffix.lower() not in MEDIA_SUFFIXES:
            continue
        stem = entry.stem
        matched = any(
            pattern.match(stem) for pattern in stem_patterns
        ) or any(
            pattern.search(entry.name)
            for pattern in token_patterns
        )
        if matched:
            checks.append(check_media_file(entry))
    return checks


def verify_new_files(
    folder: Path, before: Dict[str, int]
) -> List[Dict[str, Any]]:
    """Integrity-check files added/changed since ``before`` snapshot.

    Returns one dict per new or changed file. Media files are
    verified exactly like :func:`check_media_file` (signature,
    complete structure and SHA-256); caption/metadata sidecars
    and other non-media files are reported unverified with the
    reason ``not a media file`` and are never hashed. Symlinks
    are reported unverified and never followed.
    """
    checks: List[Dict[str, Any]] = []
    try:
        # Bounded like find_post_media: a huge folder is never
        # held in memory whole on a low-memory phone.
        entries = heapq.nsmallest(MAX_SCAN_ENTRIES, Path(folder).iterdir())
    except OSError:
        return checks
    for entry in entries:
        try:
            if entry.is_symlink():
                if entry.name not in before:
                    checks.append({
                        "name": entry.name, "size_bytes": 0,
                        "sha256": "", "verified": False,
                        "reason": "symlink not followed",
                    })
                continue
            if not entry.is_file():
                continue
            size = entry.stat().st_size
        except OSError:
            continue
        if before.get(entry.name) == size:
            continue
        if entry.suffix.lower() in MEDIA_SUFFIXES:
            checks.append(check_media_file(entry))
        else:
            checks.append({
                "name": entry.name,
                "size_bytes": size,
                "sha256": "",
                "verified": False,
                "reason": "not a media file",
            })
    return checks


# Bounds for the module 13 "copy existing files" offer: generous for
# a phone, finite so a huge tree can never run forever.
MAX_COPY_FILES = 5000
MAX_COPY_BYTES = 1024 * 1024 * 1024


def _copy_summary() -> Dict[str, Any]:
    return {
        "copied": 0,
        "bytes_copied": 0,
        "skipped_existing": 0,
        "skipped_symlink": 0,
        "skipped_other": 0,
        "failed": 0,
        "truncated": False,
    }


def _copy_one_file(
    source: Path, destination: Path, private: bool, budget: int
) -> int:
    """Stream-copy one regular file; returns bytes copied.

    The source is opened without following symlinks and the
    destination is created exclusively, so an existing file or a
    planted link is never overwritten or followed. Raises
    ``OSError`` on failure (partial destination removed) and
    ``ValueError`` when the file exceeds ``budget`` bytes.
    """
    src_fd = os.open(
        source, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    )
    try:
        src_mode = os.fstat(src_fd).st_mode & 0o777
        destination.parent.mkdir(parents=True, exist_ok=True)
        dst_fd = os.open(
            destination,
            os.O_CREAT | os.O_EXCL | os.O_WRONLY
            | getattr(os, "O_NOFOLLOW", 0),
            0o600,
        )
        total = 0
        try:
            with os.fdopen(src_fd, "rb") as src, os.fdopen(
                dst_fd, "wb"
            ) as dst:
                src_fd = -1
                while True:
                    chunk = src.read(65536)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > budget:
                        raise ValueError("copy size limit reached")
                    dst.write(chunk)
                dst.flush()
                os.fsync(dst.fileno())
        except BaseException:
            try:
                os.unlink(destination)
            except OSError:
                pass
            raise
    finally:
        if src_fd >= 0:
            os.close(src_fd)
    try:
        # Session files stay owner-only; other copies keep the
        # owner's mode, never world-readable.
        os.chmod(destination, 0o600 if private else src_mode & 0o640)
    except OSError:
        logger.debug("could not set mode of %s", destination)
    return total


def _destination_parent_safe(root: Path, relative: Path) -> bool:
    """True when no existing parent component is a symlink."""
    current = root
    for part in relative.parts[:-1]:
        current = current / part
        if current.is_symlink():
            return False
    return True


def copy_directory_contents(
    source: Path,
    destination: Path,
    max_files: int = MAX_COPY_FILES,
    max_total_bytes: int = MAX_COPY_BYTES,
) -> Dict[str, Any]:
    """Copy a folder tree's contents; never move or delete anything.

    Symlinked files and folders are skipped and counted, existing
    destination files are skipped (collision), and the copy is
    bounded by file count and total bytes. Returns a summary dict
    with copied/bytes/skipped/failed counts and ``truncated``.
    """
    summary = _copy_summary()
    src_root = Path(source).expanduser()
    dst_root = Path(destination).expanduser()
    if not src_root.is_dir() or src_root.is_symlink():
        return summary
    considered = 0
    for dirpath, dirnames, filenames in os.walk(
        src_root, followlinks=False
    ):
        kept_dirs = []
        for name in sorted(dirnames):
            if (Path(dirpath) / name).is_symlink():
                summary["skipped_symlink"] += 1
            else:
                kept_dirs.append(name)
        dirnames[:] = kept_dirs
        for name in sorted(filenames):
            if considered >= max_files:
                summary["truncated"] = True
                return summary
            considered += 1
            entry = Path(dirpath) / name
            relative = entry.relative_to(src_root)
            target = dst_root / relative
            if entry.is_symlink():
                summary["skipped_symlink"] += 1
                continue
            if not entry.is_file():
                summary["skipped_other"] += 1
                continue
            if target.exists() or target.is_symlink():
                summary["skipped_existing"] += 1
                continue
            if not _destination_parent_safe(dst_root, relative):
                summary["skipped_symlink"] += 1
                continue
            budget = max_total_bytes - summary["bytes_copied"]
            try:
                copied = _copy_one_file(
                    entry, target, name.startswith("session-"), budget
                )
            except ValueError:
                summary["truncated"] = True
                return summary
            except OSError:
                summary["failed"] += 1
                continue
            summary["copied"] += 1
            summary["bytes_copied"] += copied
    return summary


def copy_session_files(
    source: Path,
    destination: Path,
    max_files: int = 100,
    max_total_bytes: int = 64 * 1024 * 1024,
) -> Dict[str, Any]:
    """Copy only ``session-*`` files directly inside ``source``.

    The session folder may be the working directory itself, so the
    whole tree is never copied: just the saved-session files, each
    owner-only (0o600) at the destination, contents never read
    beyond the byte stream of the copy. Existing destination files
    and symlinks are skipped and counted; nothing is moved.
    """
    summary = _copy_summary()
    src_root = Path(source).expanduser()
    dst_root = Path(destination).expanduser()
    try:
        entries = sorted(src_root.iterdir())
    except OSError:
        return summary
    considered = 0
    for entry in entries:
        if not entry.name.startswith("session-"):
            continue
        if considered >= max_files:
            summary["truncated"] = True
            break
        considered += 1
        target = dst_root / entry.name
        if entry.is_symlink():
            summary["skipped_symlink"] += 1
            continue
        if not entry.is_file():
            summary["skipped_other"] += 1
            continue
        if target.exists() or target.is_symlink():
            summary["skipped_existing"] += 1
            continue
        budget = max_total_bytes - summary["bytes_copied"]
        try:
            copied = _copy_one_file(entry, target, True, budget)
        except ValueError:
            summary["truncated"] = True
            break
        except OSError:
            summary["failed"] += 1
            continue
        summary["copied"] += 1
        summary["bytes_copied"] += copied
    return summary
