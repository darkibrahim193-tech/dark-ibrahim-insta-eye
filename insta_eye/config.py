# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Configuration manager for INSTA EYE.

Settings live in ``config.json`` next to the tool (or a path given by
the caller). Precedence, lowest to highest: built-in defaults, then
``config.json``, then ``INSTA_EYE_<SETTING>`` environment variables
(for example ``INSTA_EYE_LOG_LEVEL=DEBUG``). Defaults are secure and
phone-friendly. The config file never stores passwords, cookies or
session secrets: secret-looking unknown keys are never preserved,
backed up, displayed or logged (only their names are reported).

Saved files carry ``schema_version``; files without it (every
release up to 5.0.0) are schema 0 and migrate in memory. Unknown
non-secret keys written by a newer version are preserved on save so
upgrading and downgrading never silently deletes settings.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import stat
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple

from .storage import atomic_write_bytes, atomic_write_text

LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR")

# Environment override prefix: INSTA_EYE_LOG_LEVEL, INSTA_EYE_POSTS_LIMIT, ...
ENV_PREFIX = "INSTA_EYE_"

SCHEMA_VERSION = 1
SCHEMA_KEY = "schema_version"
MAX_CONFIG_BYTES = 1024 * 1024
# A corrupt file larger than this is not copied aside before a save;
# the save is refused instead of destroying it without recovery.
MAX_RECOVERY_BYTES = 5 * 1024 * 1024

# Settings whose value is a folder. Changing one moves where future
# files go; existing files stay where they are unless the owner
# explicitly copies them (module 13 offers that, never a move).
DIRECTORY_SETTINGS = ("report_dir", "session_dir")

INT_RANGES: Dict[str, Tuple[int, int]] = {
    "follower_cap": (1, 100000),
    "posts_limit": (1, 50),
    "captions_scan_limit": (0, 50),
    "snapshot_retention": (1, 500),
    "download_timeout": (5, 120),
    "download_retries": (0, 5),
}

_SECRET_KEY_RE = re.compile(
    r"(password|passwd|secret|token|cookie|session_?id|api_?key|"
    r"private_?key|credential|auth)",
    re.IGNORECASE,
)


def is_secret_key(key: str) -> bool:
    """True for key names that must never be stored or shown."""
    return bool(_SECRET_KEY_RE.search(str(key)))


def _coerce_int(value: Any, default: int) -> int:
    """Best-effort int conversion; bools and junk give ``default``.

    A non-integral float is junk, not a number to truncate into a
    different setting.
    """
    if isinstance(value, bool):
        return default
    if isinstance(value, float):
        return int(value) if value.is_integer() else default
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        try:
            number = float(str(value).strip())
        except (TypeError, ValueError, OverflowError):
            return default
        return int(number) if number.is_integer() else default


def _coerce_str(value: Any, default: str) -> str:
    if isinstance(value, str) and value.strip():
        cleaned = value.strip()
        # NUL/control characters can never be a usable path; they
        # would crash later at mkdir/open time, so fall back early.
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
            return default
        return cleaned
    return default


def _coerce_bool(value: Any, default: Any) -> Any:
    """Best-effort bool conversion for config files and env vars."""
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        cleaned = value.strip().lower()
        if cleaned in ("true", "yes", "on", "1"):
            return True
        if cleaned in ("false", "no", "off", "0"):
            return False
    return default


@dataclass
class Config:
    """User preferences with secure defaults."""

    report_dir: str = "output"
    follower_cap: int = 1000
    posts_limit: int = 5
    captions_scan_limit: int = 10
    log_level: str = "WARNING"
    snapshot_retention: int = 20
    session_dir: str = "."
    download_timeout: int = 30
    download_retries: int = 2
    keep_original_filename: bool = False

    def validate(self) -> List[str]:
        """Return problems with the current values, exactly as held.

        Unlike :meth:`normalized` (lenient load-time coercion), this
        is the strict check used before saving: a float, a numeric
        string or a path with control characters is reported, never
        silently turned into a different value.
        """
        problems: List[str] = []
        for name in DIRECTORY_SETTINGS:
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                problems.append(f"{name} must be a non-empty path")
            elif any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
                problems.append(
                    f"{name} must not contain control characters"
                )
            elif len(value) > 1000:
                problems.append(f"{name} path is too long")
        for name, (low, high) in INT_RANGES.items():
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int):
                problems.append(f"{name} must be a whole number")
            elif not low <= value <= high:
                problems.append(
                    f"{name} must be between {low} and {high}"
                )
        if (
            not isinstance(self.log_level, str)
            or self.log_level.strip().upper() not in LOG_LEVELS
        ):
            problems.append(
                "log_level must be one of " + ", ".join(LOG_LEVELS)
            )
        if not isinstance(self.keep_original_filename, bool):
            problems.append("keep_original_filename must be true or false")
        return problems

    def normalized(self) -> "Config":
        """Return a copy with values coerced to safe types/ranges."""
        defaults = Config()

        def capped(value: Any, default: int, low: int, high: int) -> int:
            return max(low, min(_coerce_int(value, default), high))

        level = str(self.log_level).strip().upper()
        return Config(
            report_dir=_coerce_str(self.report_dir, defaults.report_dir),
            follower_cap=capped(self.follower_cap, defaults.follower_cap, 1, 100000),
            posts_limit=capped(self.posts_limit, defaults.posts_limit, 1, 50),
            captions_scan_limit=capped(
                self.captions_scan_limit, defaults.captions_scan_limit, 0, 50
            ),
            log_level=level if level in LOG_LEVELS else "WARNING",
            snapshot_retention=capped(
                self.snapshot_retention, defaults.snapshot_retention, 1, 500
            ),
            session_dir=_coerce_str(self.session_dir, defaults.session_dir),
            download_timeout=capped(
                self.download_timeout, defaults.download_timeout, 5, 120
            ),
            download_retries=capped(
                self.download_retries, defaults.download_retries, 0, 5
            ),
            keep_original_filename=_coerce_bool(
                self.keep_original_filename,
                defaults.keep_original_filename,
            ),
        )

    @property
    def report_path(self) -> Path:
        return Path(self.report_dir).expanduser()

    @property
    def session_path(self) -> Path:
        return Path(self.session_dir).expanduser()

    @property
    def resolved_report_path(self) -> Path:
        """Absolute report folder, for display (relative = cwd)."""
        return _resolved(self.report_path)

    @property
    def resolved_session_path(self) -> Path:
        """Absolute session folder, for display (relative = cwd)."""
        return _resolved(self.session_path)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _resolved(path: Path) -> Path:
    try:
        return path.resolve()
    except (OSError, RuntimeError):
        return path.absolute()


def env_override_names(
    environ: Optional[Mapping[str, str]] = None,
) -> Dict[str, str]:
    """Map setting name -> env var for overrides currently in force.

    Only names are reported, never values, so the settings view can
    mark ``INSTA_EYE_<SETTING>`` overrides without echoing them.
    """
    env = os.environ if environ is None else environ
    result: Dict[str, str] = {}
    for field_name in Config.__dataclass_fields__:
        env_name = ENV_PREFIX + field_name.upper()
        value = env.get(env_name)
        if value is not None and value.strip():
            result[field_name] = env_name
    return result


def default_config_path() -> Path:
    """Path of the config file used by the interactive tool."""
    return Path("config.json")


@dataclass
class ConfigFileState:
    """What is actually stored in one config file, honestly labelled."""

    path: Path
    status: str  # missing|ok|corrupt|oversized|symlink|not_file|unreadable
    values: Dict[str, Any] = field(default_factory=dict)
    unknown: Dict[str, Any] = field(default_factory=dict)
    secret_keys: List[str] = field(default_factory=list)
    duplicate_keys: List[str] = field(default_factory=list)
    problems: List[str] = field(default_factory=list)
    schema_version: int = 0
    digest: str = ""

    @property
    def stored_config(self) -> Config:
        """Stored known settings over defaults (no env overlay)."""
        return Config(**self.values).normalized()


def _read_bounded(path: Path) -> Tuple[bytes, str]:
    """Read a regular file without following a symlink, size-bounded."""
    flags = os.O_RDONLY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    if hasattr(os, "O_BINARY"):
        flags |= os.O_BINARY
    fd = os.open(path, flags)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("not a regular file")
        if info.st_size > MAX_CONFIG_BYTES:
            raise ValueError("config file is larger than 1 MB")
        chunks: List[bytes] = []
        total = 0
        while True:
            chunk = os.read(fd, 65536)
            if not chunk:
                break
            total += len(chunk)
            if total > MAX_CONFIG_BYTES:
                raise ValueError("config file is larger than 1 MB")
            chunks.append(chunk)
        raw = b"".join(chunks)
    finally:
        os.close(fd)
    return raw, hashlib.sha256(raw).hexdigest()


def _decode(raw: bytes) -> str:
    """Decode UTF-8 (BOM tolerated) and UTF-16 editor output."""
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")
    return raw.decode("utf-8-sig")


def read_config_file(path: Path | None = None) -> ConfigFileState:
    """Inspect a config file without applying defaults or env values."""
    cfg_path = Path(path) if path else default_config_path()
    state = ConfigFileState(path=cfg_path, status="missing")
    if cfg_path.is_symlink():
        state.status = "symlink"
        state.problems.append(
            "config file is a symbolic link and is not followed"
        )
        return state
    if not cfg_path.exists():
        return state
    if not cfg_path.is_file():
        state.status = "not_file"
        state.problems.append("config path is not a regular file")
        return state
    try:
        raw, state.digest = _read_bounded(cfg_path)
    except ValueError as exc:
        state.status = (
            "oversized" if "larger" in str(exc) else "not_file"
        )
        state.problems.append(str(exc))
        return state
    except OSError:
        state.status = "unreadable"
        state.problems.append("config file could not be read")
        return state
    duplicates: List[str] = []

    def pairs_hook(pairs: List[Tuple[str, Any]]) -> Dict[str, Any]:
        result: Dict[str, Any] = {}
        for key, value in pairs:
            if key in result and key not in duplicates:
                duplicates.append(key)
            result[key] = value
        return result

    def reject_constant(name: str) -> Any:
        raise ValueError(f"invalid JSON constant {name}")

    try:
        data = json.loads(
            _decode(raw),
            object_pairs_hook=pairs_hook,
            parse_constant=reject_constant,
        )
    except (ValueError, UnicodeDecodeError):
        state.status = "corrupt"
        state.problems.append("config file is not valid JSON")
        return state
    if not isinstance(data, dict):
        state.status = "corrupt"
        state.problems.append("config file must contain a JSON object")
        return state
    state.status = "ok"
    state.duplicate_keys = duplicates
    if duplicates:
        state.problems.append(
            "duplicate keys (last value used): " + ", ".join(duplicates)
        )
    known = set(Config.__dataclass_fields__)
    for key, value in data.items():
        if key == SCHEMA_KEY:
            version = _coerce_int(value, -1)
            state.schema_version = version
            if version < 0 or version > SCHEMA_VERSION:
                state.problems.append(
                    f"unsupported {SCHEMA_KEY}: {value!r} "
                    f"(this version supports up to {SCHEMA_VERSION})"
                )
        elif key in known:
            state.values[key] = value
        elif is_secret_key(key):
            state.secret_keys.append(key)
        else:
            state.unknown[key] = value
    if state.secret_keys:
        state.problems.append(
            "secret-looking keys are ignored and removed on save: "
            + ", ".join(sorted(state.secret_keys))
        )
    return state


def load_config(
    path: Path | None = None,
    environ: Optional[Mapping[str, str]] = None,
) -> Config:
    """Load config; missing/corrupt files give safe defaults.

    Precedence: defaults < ``config.json`` values <
    ``INSTA_EYE_<SETTING>`` environment variables. ``environ`` is
    injectable for tests; ``None`` reads the process environment.
    """
    cfg_path = Path(path) if path else default_config_path()
    state = read_config_file(cfg_path)
    values: Dict[str, Any] = {}
    if state.status == "ok":
        values = dict(state.values)
    elif state.status != "missing":
        logging.getLogger(__name__).warning(
            "config file %s could not be used (%s); using defaults",
            cfg_path,
            state.status,
        )
    env = os.environ if environ is None else environ
    for field_name in Config.__dataclass_fields__:
        env_value = env.get(ENV_PREFIX + field_name.upper())
        if env_value is not None and env_value.strip():
            values[field_name] = env_value.strip()
    try:
        cfg = Config(**values)
    except TypeError:
        return Config()
    return cfg.normalized()


def _payload(config: Config, unknown: Mapping[str, Any]) -> str:
    data: Dict[str, Any] = {SCHEMA_KEY: SCHEMA_VERSION}
    data.update(config.to_dict())
    for key, value in unknown.items():
        if key not in data and not is_secret_key(key):
            data[key] = value
    return json.dumps(data, indent=2) + "\n"


def _unique_sibling(path: Path, label: str) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    candidate = path.with_name(f"{path.stem}-{label}-{stamp}{path.suffix}")
    counter = 1
    while candidate.exists() or candidate.is_symlink():
        counter += 1
        candidate = path.with_name(
            f"{path.stem}-{label}-{stamp}-{counter}{path.suffix}"
        )
    return candidate


def _preserve_raw(path: Path, label: str) -> Optional[Path]:
    """Copy an existing file aside owner-only, bounded, no symlinks."""
    if path.is_symlink() or not path.is_file():
        return None
    if path.stat().st_size > MAX_RECOVERY_BYTES:
        raise ValueError(
            "existing config file is too large to preserve safely; "
            "nothing was overwritten"
        )
    flags = os.O_RDONLY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    fd = os.open(path, flags)
    try:
        raw = b""
        while len(raw) <= MAX_RECOVERY_BYTES:
            chunk = os.read(fd, 65536)
            if not chunk:
                break
            raw += chunk
    finally:
        os.close(fd)
    if len(raw) > MAX_RECOVERY_BYTES:
        raise ValueError(
            "existing config file is too large to preserve safely; "
            "nothing was overwritten"
        )
    target = _unique_sibling(path, label)
    atomic_write_bytes(target, raw)
    try:
        os.chmod(target, 0o600)
    except OSError:
        pass
    return target


def save_config(
    config: Config,
    path: Path | None = None,
    expected_digest: Optional[str] = None,
) -> Path:
    """Validate and atomically save ``config``; returns the file path.

    Unknown non-secret keys already in the file are preserved.
    A corrupt/unreadable existing file is copied aside first, so a
    save never destroys the only copy. A symlinked config path is
    refused rather than silently replaced. ``expected_digest``
    guards against overwriting a change made since the file was
    read.
    """
    cfg = config.normalized()
    problems = cfg.validate()
    if problems:
        raise ValueError("; ".join(problems))
    cfg_path = Path(path) if path else default_config_path()
    state = read_config_file(cfg_path)
    if state.status == "symlink":
        raise ValueError(
            "config file is a symbolic link; refusing to replace it"
        )
    if state.status == "not_file":
        raise ValueError("config path is not a regular file")
    if expected_digest is not None and state.digest != expected_digest:
        raise ValueError(
            "config file changed since it was read; nothing was saved"
        )
    unknown: Dict[str, Any] = {}
    if state.status == "ok":
        if state.schema_version > SCHEMA_VERSION:
            raise ValueError(
                "config file uses a newer schema; refusing to "
                "overwrite it with this version"
            )
        unknown = state.unknown
    elif state.status != "missing":
        _preserve_raw(cfg_path, "corrupt")
    atomic_write_text(cfg_path, _payload(cfg, unknown))
    try:
        os.chmod(cfg_path, 0o600)
    except OSError:
        pass
    return cfg_path


def backup_config(
    path: Path | None = None,
    config: Optional[Config] = None,
) -> Tuple[Path, List[str]]:
    """Write a validated backup next to the config file.

    Backs up the stored file; when no file exists yet, backs up
    ``config`` (or defaults) so the action always produces a real,
    restorable file. Secret-looking keys are excluded and their
    names returned. Returns ``(backup_path, excluded_key_names)``.
    """
    cfg_path = Path(path) if path else default_config_path()
    state = read_config_file(cfg_path)
    if state.status == "ok":
        stored = state.stored_config
        unknown = state.unknown
        excluded = sorted(state.secret_keys)
    elif state.status == "missing":
        stored = (config or Config()).normalized()
        unknown = {}
        excluded = []
    else:
        raise ValueError(
            f"config file cannot be backed up ({state.status}); "
            "fix or reset it first"
        )
    target = _unique_sibling(cfg_path, "backup")
    atomic_write_text(target, _payload(stored, unknown))
    try:
        os.chmod(target, 0o600)
    except OSError:
        pass
    return target, excluded


def list_config_backups(path: Path | None = None) -> List[Path]:
    """Backup files next to the config, newest first, bounded."""
    cfg_path = Path(path) if path else default_config_path()
    folder = cfg_path.parent
    if not folder.is_dir():
        return []
    found: List[Path] = []
    try:
        entries = list(folder.iterdir())
    except OSError:
        return []
    for entry in entries[:2000]:
        if (
            entry.name.startswith(cfg_path.stem + "-")
            and entry.suffix == cfg_path.suffix
            and not entry.is_symlink()
            and entry.is_file()
        ):
            found.append(entry)
    found.sort(key=lambda item: item.name, reverse=True)
    return found[:20]


def validate_backup(path: Path) -> Tuple[ConfigFileState, List[str]]:
    """Strictly validate a backup before any restore.

    Out-of-range or wrongly typed known values are problems here,
    not values to clamp silently into different settings.
    """
    state = read_config_file(path)
    problems = list(state.problems)
    if state.status != "ok":
        return state, problems or [f"backup is {state.status}"]
    if state.duplicate_keys:
        problems.append("backup contains duplicate keys")
    if state.schema_version > SCHEMA_VERSION:
        problems.append("backup uses a newer schema")
    # Strict per-value check on the raw stored values.
    defaults = Config().to_dict()
    for key, value in state.values.items():
        if key in INT_RANGES:
            low, high = INT_RANGES[key]
            coerced = _coerce_int(value, -10**9)
            if isinstance(value, bool) or coerced == -10**9:
                problems.append(f"{key} must be a whole number")
            elif not low <= coerced <= high:
                problems.append(f"{key} must be between {low} and {high}")
        elif key in DIRECTORY_SETTINGS:
            if _coerce_str(value, "") == "":
                problems.append(f"{key} must be a non-empty path")
        elif key == "log_level":
            if str(value).strip().upper() not in LOG_LEVELS:
                problems.append("log_level is not a supported level")
        elif key == "keep_original_filename":
            if _coerce_bool(value, None) is None:
                problems.append("keep_original_filename must be true or false")
    merged = dict(defaults)
    merged.update(state.values)
    problems.extend(
        problem
        for problem in Config(**merged).normalized().validate()
        if problem not in problems
    )
    return state, problems


def restore_config(
    backup_path: Path,
    path: Path | None = None,
) -> Tuple[Path, Optional[Path]]:
    """Restore a validated backup, preserving the current file first.

    Returns ``(config_path, preserved_previous_path_or_None)``.
    Nothing changes when the backup does not validate.
    """
    cfg_path = Path(path) if path else default_config_path()
    state, problems = validate_backup(Path(backup_path))
    if problems:
        raise ValueError(
            "backup did not validate: " + "; ".join(problems)
        )
    current = read_config_file(cfg_path)
    if current.status == "symlink":
        raise ValueError(
            "config file is a symbolic link; refusing to replace it"
        )
    preserved: Optional[Path] = None
    if current.status != "missing":
        preserved = _preserve_raw(cfg_path, "pre-restore")
    atomic_write_text(
        cfg_path, _payload(state.stored_config, state.unknown)
    )
    try:
        os.chmod(cfg_path, 0o600)
    except OSError:
        pass
    return cfg_path, preserved


def config_status(
    path: Path | None = None,
    environ: Optional[Mapping[str, str]] = None,
) -> Dict[str, Any]:
    """Honest one-look status for the settings view (names only)."""
    cfg_path = Path(path) if path else default_config_path()
    state = read_config_file(cfg_path)
    backups = list_config_backups(cfg_path)
    return {
        "file_status": state.status,
        "schema_version": state.schema_version,
        "unknown_keys": sorted(state.unknown),
        "secret_keys": sorted(state.secret_keys),
        "duplicate_keys": list(state.duplicate_keys),
        "problems": list(state.problems),
        "env_overrides": env_override_names(environ),
        "backup_count": len(backups),
        "latest_backup": str(backups[0]) if backups else "",
        "digest": state.digest,
    }


def preserve_config_file(
    path: Path | None = None, label: str = "preserved"
) -> Optional[Path]:
    """Copy the current config file aside exactly as it is.

    Used before a reset replaces even a corrupt file, so recovery
    is always possible. Returns None when there is no file.
    """
    cfg_path = Path(path) if path else default_config_path()
    return _preserve_raw(cfg_path, label)
