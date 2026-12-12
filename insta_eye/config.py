"""Configuration manager for INSTA EYE.

Settings live in ``config.json`` next to the tool (or a path given by
the caller). Defaults are secure and phone-friendly. The config file
never stores passwords, cookies or session secrets.
"""

from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List

from .storage import atomic_write_text

LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR")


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

    def validate(self) -> List[str]:
        """Return a list of problems with the current values."""
        problems: List[str] = []
        if not isinstance(self.report_dir, str) or not self.report_dir.strip():
            problems.append("report_dir must be a non-empty path")
        if not isinstance(self.session_dir, str) or not self.session_dir.strip():
            problems.append("session_dir must be a non-empty path")
        if not (1 <= int(self.follower_cap) <= 100000):
            problems.append("follower_cap must be between 1 and 100000")
        if not (1 <= int(self.posts_limit) <= 50):
            problems.append("posts_limit must be between 1 and 50")
        if not (0 <= int(self.captions_scan_limit) <= 50):
            problems.append("captions_scan_limit must be between 0 and 50")
        if str(self.log_level).upper() not in LOG_LEVELS:
            problems.append("log_level must be one of " + ", ".join(LOG_LEVELS))
        if not (1 <= int(self.snapshot_retention) <= 500):
            problems.append("snapshot_retention must be between 1 and 500")
        return problems

    def normalized(self) -> "Config":
        """Return a copy with values coerced to safe types/ranges."""
        return Config(
            report_dir=str(self.report_dir).strip() or "output",
            follower_cap=max(1, min(int(self.follower_cap), 100000)),
            posts_limit=max(1, min(int(self.posts_limit), 50)),
            captions_scan_limit=max(0, min(int(self.captions_scan_limit), 50)),
            log_level=str(self.log_level).upper()
            if str(self.log_level).upper() in LOG_LEVELS
            else "WARNING",
            snapshot_retention=max(1, min(int(self.snapshot_retention), 500)),
            session_dir=str(self.session_dir).strip() or ".",
        )

    @property
    def report_path(self) -> Path:
        return Path(self.report_dir).expanduser()

    @property
    def session_path(self) -> Path:
        return Path(self.session_dir).expanduser()

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def default_config_path() -> Path:
    """Path of the config file used by the interactive tool."""
    return Path("config.json")


def load_config(path: Path | None = None) -> Config:
    """Load config from ``path``; missing/corrupt files give defaults."""
    cfg_path = Path(path) if path else default_config_path()
    if not cfg_path.is_file():
        return Config()
    try:
        data = json.loads(cfg_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        logging.getLogger(__name__).warning(
            "config file %s could not be read; using defaults", cfg_path
        )
        return Config()
    if not isinstance(data, dict):
        return Config()
    known = {f for f in Config.__dataclass_fields__}  # type: ignore[attr-defined]
    values = {k: v for k, v in data.items() if k in known}
    try:
        cfg = Config(**values)
    except TypeError:
        return Config()
    return cfg.normalized()


def save_config(config: Config, path: Path | None = None) -> Path:
    """Validate and atomically save ``config``; returns the file path."""
    cfg = config.normalized()
    problems = cfg.validate()
    if problems:
        raise ValueError("; ".join(problems))
    cfg_path = Path(path) if path else default_config_path()
    atomic_write_text(cfg_path, json.dumps(cfg.to_dict(), indent=2) + "\n")
    return cfg_path
