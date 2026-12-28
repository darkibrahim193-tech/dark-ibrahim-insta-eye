# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""INSTA EYE application: menu dispatch and module handlers.

Modules 1-7 preserve the v4.0.4 workflow; 8-13 add profile/follow
intelligence, reporting, username intelligence, public information
analysis and the configuration manager. Every menu option is wired
to a real implementation.
"""

from __future__ import annotations

import argparse
import logging
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import unquote, urlparse

from . import __version__, ui
from .about import (
    DEVELOPER_NAME,
    DEVELOPER_TITLE,
    PROFILE_LINKS,
    SLOGAN,
    about_sections,
    open_profile_link,
    section_groups,
)
from .analysis import SIMILARITY_NOTE, analyze_links, metadata_completeness
from .compare import (
    checkpoint_path,
    clear_follow_checkpoint,
    compare_follow_lists,
    export_follow_list,
    export_usernames,
    load_follow_checkpoint,
    read_username_file_detailed,
    write_follow_checkpoint,
)
from .config import (
    DIRECTORY_SETTINGS,
    Config,
    backup_config,
    config_status,
    default_config_path,
    env_override_names,
    list_config_backups,
    load_config,
    preserve_config_file,
    read_config_file,
    restore_config,
    save_config,
    validate_backup,
)
from .dependencies import dependency_error_message, dependency_ready, format_diagnostics
from .errors import ErrorInfo, classify_error, error_info, setup_logging
from .extract import (
    analyze_bio,
    extract_contacts,
    extract_links,
    merge_contacts,
)
from .profile import (
    analyze_profile,
    compare_profiles,
    download_image,
    fmt_num,
    profile_fields,
    profile_to_dict,
    safe_attr,
)
from .reports import (
    build_report_envelope,
    filter_reports_detailed,
    generate_report,
    listing_payload,
    render_csv,
    render_json,
    render_listing_txt,
    report_inventory,
    report_owner_label,
)
from .session import SessionManager
from .snapshots import (
    clear_snapshots,
    latest_diff,
    list_snapshots,
    save_snapshot,
    snapshot_completeness_trend,
    snapshot_inventory,
)
from .storage import (
    MEDIA_SUFFIXES,
    atomic_write_text,
    copy_directory_contents,
    copy_session_files,
    directory_snapshot,
    find_post_media,
    safe_filename,
    unique_path,
    verify_new_files,
    write_lines,
)
from .username_intel import (
    DEFAULT_MIN_SIMILARITY,
    compare_usernames,
    parse_similarity_threshold,
    similar_usernames_detailed,
)
from .validation import (
    confined_path,
    parse_profile_reference,
    user_output_dir,
    validate_username,
)

logger = logging.getLogger("insta_eye.app")


class InstaEyeApp:
    """Interactive INSTA EYE application."""

    def __init__(
        self,
        config: Optional[Config] = None,
        config_path: Optional[Path] = None,
        session: Optional[SessionManager] = None,
        input_fn: Callable[[str], str] = input,
    ) -> None:
        self.config_path = config_path or default_config_path()
        self.config = config or load_config(self.config_path)
        self.input = input_fn
        self.session = session or SessionManager(self.config.session_path)
        setup_logging(self.config.log_level)

    # -- helpers -----------------------------------------------------
    @property
    def report_dir(self) -> Path:
        return self.config.report_path

    def _loader_ready(self) -> bool:
        """True only when this interpreter can import instaloader."""
        if not dependency_ready("instaloader"):
            ui.error(dependency_error_message("instaloader"))
            return False
        return True

    def _show_error(
        self, exc: BaseException, module: str, prefix: str = "",
        warn: bool = False,
    ) -> str:
        """Surface one failure with its stable code and next step.

        Every module failure goes through here so the terminal
        always shows ``[IE-xxxx] message`` plus safe guidance, and
        the log records category/code only (never raw secrets).
        Returns the error category.
        """
        info = classify_error(exc, module)
        logger.warning("%s failed (%s/%s)", module, info.category, info.code)
        show = ui.warn if warn else ui.error
        show(f"[{info.code}] {prefix}{info.message}")
        if info.suggestion and info.suggestion not in info.message:
            ui.plain(f"  Next: {info.suggestion}", "grey70")
        return info.category

    @staticmethod
    def _unavailable_note(data: Dict[str, Any], field: str) -> Optional[str]:
        """Explicit restricted-status text for a field, if it failed."""
        category = (data.get("unavailable_fields") or {}).get(field)
        if category is None:
            return None
        reasons = {
            "login_required": "login required - use option [7] first",
            "private": "private account",
            "forbidden": "Instagram refused this field",
            "rate_limited": "rate limited - wait and retry",
            "timeout": "request timed out",
            "connection": "connection problem",
            "not_found": "not found",
        }
        return f"Unavailable ({reasons.get(category, category)})"

    def _display(self, data: Dict[str, Any], field: str, value: str) -> str:
        return self._unavailable_note(data, field) or value

    def _warn_unavailable(self, data: Dict[str, Any]) -> None:
        fields = data.get("unavailable_fields") or {}
        for field in sorted(fields):
            state = (
                "login_required"
                if fields[field] == "login_required"
                else "restricted"
            )
            ui.status_line(
                state, f"{field}: {self._unavailable_note(data, field)}"
            )

    # Fetch failures in these categories stop any further fetching
    # in the same flow (rate limit, login/session/checkpoint and
    # dependency problems are never retried around).
    _FETCH_HARD_STOPS = frozenset({
        "rate_limited", "login_required", "session_expired",
        "checkpoint", "forbidden", "dependency_unavailable",
    })

    def _fetch_profile(
        self, username: str
    ) -> Tuple[Optional[Any], Optional[ErrorInfo]]:
        """Fetch one profile; return ``(profile, error_info)``.

        Exactly one of the two values is set. Nothing is displayed
        here, so callers such as profile comparison can present a
        partial result with the stable error code instead of
        losing the side that did load.
        """
        if not self._loader_ready():
            # _loader_ready already showed the exact install
            # command for this Python; the structured info below
            # is for callers that render a partial result.
            return None, error_info(
                "dependency_unavailable",
                "instaloader is not available in this Python.",
                "profile fetch",
            )
        import instaloader

        try:
            profile = instaloader.Profile.from_username(
                self.session.loader.context, username
            )
            return profile, None
        except Exception as exc:  # noqa: BLE001 - mapped for the user
            info = classify_error(exc, "profile fetch")
            logger.warning(
                "profile fetch failed (%s/%s)", info.category, info.code
            )
            return None, info

    def get_profile(self, username: str) -> Optional[Any]:
        """Fetch a profile, mapping errors to clear messages."""
        profile, info = self._fetch_profile(username)
        if info is not None:
            if info.category == "dependency_unavailable":
                # Already displayed with the install command.
                return None
            ui.error(f"[{info.code}] {info.message}")
            if info.suggestion and info.suggestion not in info.message:
                ui.plain(f"  Next: {info.suggestion}", "grey70")
            return None
        return profile

    def ensure_login(self) -> bool:
        if self.session.is_logged_in:
            return True
        ui.warn("This module needs an Instagram login.")
        answer = self.input("[?] Log in now? (y/n): ").strip().lower()
        if answer not in ("y", "yes"):
            return False
        ok, message = self.session.interactive_login(
            input_fn=self.input, notify_fn=ui.warn
        )
        (ui.success if ok else ui.error)(message)
        return ok

    def _collect_follow_list(
        self,
        profile: Any,
        kind: str,
        cap: int,
        initial_names: List[str],
        checkpoint_writer: Optional[Callable[[List[str]], Any]] = None,
    ) -> Dict[str, Any]:
        """Collect one follow list, preserving partial progress.

        Resumed usernames count toward the cap and are merged
        without duplicates. A rate-limit, login, session, private,
        forbidden or checkpoint response stops collection at once;
        the caller checkpoints the partial list and labels it
        partial instead of exporting it as complete.
        """
        started = time.monotonic()
        names: List[str] = []
        seen = set()
        duplicates = 0
        for raw_initial in initial_names:
            valid, normalized, _ = validate_username(raw_initial)
            if not valid:
                continue
            name = normalized.lower()
            if name in seen:
                duplicates += 1
                continue
            seen.add(name)
            names.append(name)
        initial_count = len(names)
        skipped_invalid = 0
        scanned = 0
        complete = False
        capped = False
        interrupted = False
        scan_limited = False
        stop_category = ""
        failure: Optional[BaseException] = None
        # Bound the entries examined, not only the unique names
        # kept: an iterator repeating duplicates or invalid
        # entries must not paginate forever. The allowance covers
        # a resumed run re-scanning its checkpointed names plus
        # ordinary duplicates before the cap is reached.
        scan_limit = cap + max(1000, cap)
        # Scale progress/checkpoint cadence with the cap so a
        # large list does not flood a phone terminal or rewrite
        # the whole checkpoint thousands of times; interruption
        # and hard stops still checkpoint the final state.
        progress_interval = (
            10 if cap <= 100 else max(50, cap // 100)
        )
        checkpoint_interval = max(50, cap // 100)
        if initial_count >= cap:
            complete = True
            capped = True
        else:
            try:
                iterator = (
                    profile.get_followers()
                    if kind == "followers"
                    else profile.get_followees()
                )
                for person in iterator:
                    scanned += 1
                    if scanned > scan_limit:
                        scan_limited = True
                        stop_category = "scan_limit"
                        break
                    raw_name, category = safe_attr(person, "username", "")
                    if category is not None:
                        logger.warning(
                            "skipped a %s entry (%s)", kind, category
                        )
                        if category in self._POSTS_HARD_STOP:
                            stop_category = category
                            break
                        skipped_invalid += 1
                        continue
                    if not isinstance(raw_name, str):
                        skipped_invalid += 1
                        continue
                    valid, normalized, _ = validate_username(raw_name)
                    if not valid:
                        skipped_invalid += 1
                        continue
                    name = normalized.lower()
                    if name in seen:
                        duplicates += 1
                        continue
                    seen.add(name)
                    names.append(name)
                    new_count = len(names) - initial_count
                    if (
                        checkpoint_writer is not None
                        and new_count % checkpoint_interval == 0
                    ):
                        checkpoint_writer(list(names))
                    if new_count % progress_interval == 0:
                        elapsed_now = time.monotonic() - started
                        rate = (
                            f"{new_count * 60 / elapsed_now:.0f} users/min"
                            if elapsed_now >= 0.1 else "rate n/a"
                        )
                        ui.plain(
                            f"  ... {len(names)}/{cap} {kind} collected "
                            f"({elapsed_now:.1f}s elapsed, {rate})",
                            "cyan",
                        )
                    if len(names) >= cap:
                        capped = True
                        complete = True
                        ui.warn(
                            f"Reached the cap of {cap} {kind}."
                        )
                        break
                else:
                    complete = True
            except KeyboardInterrupt:
                interrupted = True
                stop_category = "interrupted"
            except Exception as exc:  # noqa: BLE001 - caller classifies
                failure = exc
        elapsed = time.monotonic() - started
        return {
            "names": names,
            "initial_count": initial_count,
            "new_count": len(names) - initial_count,
            "duplicates_removed": duplicates,
            "skipped_invalid": skipped_invalid,
            "scanned": scanned,
            "complete": complete,
            "partial": not complete,
            "capped": capped,
            "interrupted": interrupted,
            "scan_limited": scan_limited,
            "stop_category": stop_category,
            "exception": failure,
            "elapsed": elapsed,
        }

    # -- module 1: profile info --------------------------------------
    def profile_info(self) -> None:
        username = ui.ask_username(self.input)
        if not username:
            return
        ui.info(f"Fetching @{username} ...")
        profile = self.get_profile(username)
        if profile is None:
            return
        data = profile_to_dict(profile)
        rows = [
            ("Username", self._display(
                data, "username",
                f"@{data['username']}" if data["username"] else "N/A")),
            ("Full Name", self._display(data, "full_name", data["full_name"] or "N/A")),
            ("User ID", self._display(
                data, "userid",
                str(data["userid"]) if data["userid"] is not None else "N/A")),
            ("Bio", self._display(data, "biography", data["biography"] or "N/A")),
            ("External URL", self._display(
                data, "external_url", data["external_url"] or "N/A")),
            ("Followers", self._display(data, "followers", fmt_num(data["followers"]))),
            ("Following", self._display(data, "following", fmt_num(data["following"]))),
            ("Posts", self._display(data, "posts", fmt_num(data["posts"]))),
            ("Private", self._display(
                data, "is_private", "Yes" if data["is_private"] else "No")),
            ("Verified", self._display(
                data, "is_verified", "Yes" if data["is_verified"] else "No")),
            ("Business", self._display(
                data, "is_business_account",
                "Yes" if data["is_business_account"] else "No")),
            ("Profile Pic URL", self._display(
                data, "profile_pic_url", data["profile_pic_url"] or "N/A")),
        ]
        collected_at = datetime.now(timezone.utc)
        collected = collected_at.strftime("%Y-%m-%d %H:%M UTC")
        ui.show_key_values(
            f"Profile @{data['username']}" if data["username"]
            else "Profile Info", rows,
            subtitle=f"Source: public profile - collected {collected}",
        )
        fields = profile_fields(
            data, collected_at=collected_at.isoformat()
        )
        completeness = metadata_completeness(fields)
        ui.info(
            f"Fields: {completeness['available']}/"
            f"{completeness['total_fields']} available "
            f"({completeness['percent_available']}%), "
            f"{completeness['empty']} empty, "
            f"{completeness['restricted']} restricted, "
            f"{completeness['unavailable']} unavailable."
        )
        save_format = self._ask_save_format()
        try:
            folder = user_output_dir(self.report_dir, username)
            if save_format == "json":
                info_path = unique_path(
                    confined_path(folder, f"{username.lower()}_info.json")
                )
                payload = {
                    "profile": data,
                    "fields": fields,
                    "metadata_completeness": completeness,
                }
                envelope = build_report_envelope(
                    "Profile Info",
                    payload,
                    target=f"@{username.lower()}",
                    source="public profile",
                )
                atomic_write_text(
                    info_path, render_json("Profile Info", payload, envelope)
                )
            else:
                info_path = unique_path(
                    confined_path(folder, f"{username.lower()}_info.txt")
                )
                # The TXT report is meant to be read in a terminal:
                # untrusted profile text must not carry escape or
                # bidi sequences into the saved file.
                lines = [
                    f"{key:<16}: {ui.sanitize_terminal_text(value)}"
                    for key, value in rows
                ]
                lines.append(
                    f"{'Fields':<16}: "
                    f"{completeness['available']}/"
                    f"{completeness['total_fields']} available, "
                    f"{completeness['empty']} empty, "
                    f"{completeness['restricted']} restricted, "
                    f"{completeness['unavailable']} unavailable"
                )
                write_lines(
                    info_path,
                    ["DARK IBRAHIM INSTA EYE - Profile Info", ""] + lines,
                )
            ui.success(f"Saved to {info_path}")
        except (OSError, ValueError) as exc:
            # ValueError: output folder escapes the report dir
            # (e.g. a symlinked user folder pointing outside).
            self._show_error(exc, "profile info save")
        if data["username"]:
            try:
                save_snapshot(
                    self.report_dir, data, self.config.snapshot_retention
                )
            except (OSError, ValueError) as exc:
                # ValueError: server-returned username is not a
                # valid path component; skip tracking, keep result.
                self._show_error(exc, "profile snapshot save", warn=True)
            else:
                ui.success("Profile snapshot saved for change tracking.")
        else:
            ui.warn(
                "Snapshot skipped: the profile username was "
                "unavailable, so there is nothing reliable to track."
            )

    def _ask_save_format(
        self, formats: Tuple[str, ...] = ("txt", "json")
    ) -> str:
        """Save format choice; blank keeps the txt default."""
        choices = "/".join(formats)
        while True:
            raw = self.input(
                f"[?] Save format ({choices}; blank = txt): "
            ).strip().lower().lstrip(".")
            if not raw:
                return "txt"
            if raw in formats:
                return raw
            ui.error(
                "[IE-1003] Invalid save format. "
                f"Enter {', '.join(formats)}, or blank for txt."
            )

    # -- module 2: profile picture ------------------------------------
    def download_profile_pic(self) -> None:
        username = ui.ask_username(self.input)
        if not username:
            return
        ui.info(f"Fetching @{username} ...")
        profile = self.get_profile(username)
        if profile is None:
            return
        data = profile_to_dict(profile)
        url = data["profile_pic_url"]
        # Prefer the HD picture when the library exposes one; any
        # failure reading it falls back to the standard URL.
        hd_url, _hd_error = safe_attr(profile, "profile_pic_url_hd")
        if isinstance(hd_url, str) and hd_url.strip().lower() \
                .startswith("https://"):
            url = hd_url.strip()
        if not url:
            note = self._unavailable_note(data, "profile_pic_url")
            ui.error(
                f"Profile picture URL {note.lower()}."
                if note
                else "No profile picture URL available for this account."
            )
            return
        try:
            folder = user_output_dir(self.report_dir, username)
        except Exception as exc:  # noqa: BLE001 - coded for user
            self._show_error(exc, "profile picture download")
            return
        if self.config.keep_original_filename:
            # The URL basename is untrusted input: percent-decode
            # it, then reduce it to one safe filename component
            # inside the user's output folder. The extension is
            # corrected to the real image format during download.
            basename = unquote(
                urlparse(url).path.rsplit("/", 1)[-1]
            )
            filename = safe_filename(basename, "profile_pic.jpg")
        else:
            filename = "profile_pic.jpg"
        try:
            out_path = confined_path(folder, filename)
        except Exception as exc:  # noqa: BLE001 - coded for user
            self._show_error(exc, "profile picture download")
            return
        ui.info("Downloading profile picture ...")
        shown = {"percent": -1}

        def _progress(done: int, total: Optional[int]) -> None:
            if total:
                percent = min(100, int(done * 100 / total))
                if percent != shown["percent"] and percent % 25 == 0:
                    shown["percent"] = percent
                    ui.progress_line(done, total)

        try:
            meta = download_image(
                url,
                out_path,
                timeout=self.config.download_timeout,
                retries=self.config.download_retries,
                progress_fn=_progress,
            )
        except Exception as exc:  # noqa: BLE001
            self._show_error(exc, "profile picture download")
            return
        saved = meta.get("path", str(out_path))
        width = meta.get("width")
        height = meta.get("height")
        dimensions = (
            f"{width}x{height}"
            if isinstance(width, int) and isinstance(height, int)
            and width > 0 and height > 0
            else "dimensions unknown"
        )
        image_format = str(meta.get("format") or "unknown").upper()
        size_kb = meta.get("size_kb")
        if not isinstance(size_kb, (int, float)):
            size_bytes = meta.get("size_bytes")
            size_kb = (
                round(size_bytes / 1024, 1)
                if isinstance(size_bytes, int)
                else "unknown"
            )
        sha256 = str(meta.get("sha256") or "")
        digest = f"{sha256[:12]}..." if sha256 else "unknown"
        if meta.get("duplicate"):
            ui.success(
                f"Already downloaded (identical file): {saved}"
            )
        else:
            ui.success(f"Saved to {saved}")
        ui.info(
            f"Format: {image_format} | Dimensions: {dimensions} | "
            f"Size: {size_kb} KB | SHA-256 {digest} verified"
        )

    # -- module 3: posts / reels ---------------------------------------
    # Categories where continuing would only repeat a refusal:
    # stop at once, never retry in a storm.
    _POSTS_HARD_STOP = frozenset({
        "rate_limited", "login_required", "session_expired",
        "private", "forbidden", "checkpoint", "bad_credentials",
    })

    @staticmethod
    def _format_bytes(size: int) -> str:
        size = max(0, size)
        if size >= 1024 * 1024 * 1024:
            return f"{size / (1024 * 1024 * 1024):.1f} GB"
        if size >= 1024 * 1024:
            return f"{size / (1024 * 1024):.1f} MB"
        return f"{size / 1024:.1f} KB"

    def _posts_default_limit(self) -> int:
        """Config default clamped to the 1-50 tool range."""
        raw = self.config.posts_limit
        if isinstance(raw, bool) or not isinstance(raw, int):
            try:
                raw = int(str(raw).strip())
            except (TypeError, ValueError):
                raw = 5
        return max(1, min(raw, 50))

    def _ask_posts_limit(self) -> int:
        """Validated post count: blank = config default, cap 50."""
        default = self._posts_default_limit()
        while True:
            raw = self.input(
                "[?] How many latest posts? "
                f"(default {default}, max 50): "
            ).strip()
            if not raw:
                return default
            # Decimal digits only (any script's digits count, so
            # a phone keyboard in another language still works);
            # signs, underscores and decimals are not a count.
            value = (
                int(raw) if len(raw) <= 10 and raw.isdecimal() else 0
            )
            if 1 <= value <= 50:
                return value
            ui.error(
                "[IE-1003] Invalid count. Enter a number from 1 to "
                "50, or blank for the default."
            )

    def _post_identity(self, post: Any) -> Tuple[str, List[str]]:
        """Shortcode plus filename stems a saved post may carry."""
        raw_code, _ = safe_attr(post, "shortcode", "")
        shortcode = str(raw_code or "")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", shortcode):
            # A real shortcode is short and filename-safe; anything
            # else is untrusted noise, never a match token or a
            # value to print back.
            shortcode = ""
        stems: List[str] = []
        date_utc, _ = safe_attr(post, "date_utc", None)
        if isinstance(date_utc, datetime):
            stems.append(date_utc.strftime("%Y-%m-%d_%H-%M-%S_UTC"))
        try:
            formatted = self.session.loader.format_filename(post)
        except Exception:  # noqa: BLE001 - stem hint only
            formatted = None
        if isinstance(formatted, str) and formatted:
            stem = Path(formatted).stem
            if stem and len(stem) <= 255 and stem not in stems:
                stems.append(stem)
        return shortcode, stems

    @staticmethod
    def _post_expected_media(post: Any) -> Optional[int]:
        """Media files a complete post should have, when known.

        A carousel reports its item count; a single photo or reel
        reports one. Unknown or untrustworthy counts return
        ``None`` and the caller requires at least one verified
        media file instead of guessing.
        """
        raw, category = safe_attr(post, "mediacount", None)
        if category is not None:
            return None
        if isinstance(raw, bool) or not isinstance(raw, int):
            return None
        return raw if 1 <= raw <= 20 else None

    @staticmethod
    def _count_verified(
        stats: Dict[str, Any], checks: List[Dict[str, Any]]
    ) -> None:
        """Add verified files to the totals, each name once."""
        counted = stats.setdefault("counted_verified", set())
        for check in checks:
            if check["name"] in counted:
                continue
            counted.add(check["name"])
            stats["verified_files"] += 1
            stats["verified_bytes"] += check["size_bytes"]

    def _attempt_post(
        self, post: Any, target: Path, stats: Dict[str, Any],
        label: str, started: float,
    ) -> str:
        """Download one post, or skip it when already verified.

        Returns "downloaded", "skipped", "failed" or "hard_stop".
        A post counts as done only when its verified media files
        cover the expected media count (or at least one verified
        media file when the count is unknown): a caption sidecar,
        a corrupt file or an empty result is never reported as a
        download. Existing files are only read for verification,
        never deleted or overwritten by this tool.
        """
        shortcode, stems = self._post_identity(post)
        expected = self._post_expected_media(post)
        existing = find_post_media(
            target, stems=stems,
            tokens=[shortcode] if shortcode else [],
        )
        verified_existing = [c for c in existing if c["verified"]]
        for check in existing:
            if not check["verified"]:
                stats["unverified"].append(check)
        elapsed = time.monotonic() - started
        if verified_existing and (
            expected is None or len(verified_existing) >= expected
        ):
            size = sum(c["size_bytes"] for c in verified_existing)
            self._count_verified(stats, verified_existing)
            ui.info(
                f"{label} skipped - already verified "
                f"({len(verified_existing)} file(s), "
                f"{self._format_bytes(size)}, {elapsed:.1f}s elapsed)"
            )
            return "skipped"
        try:
            result = self.session.loader.download_post(
                post, target=str(target)
            )
        except KeyboardInterrupt:
            raise
        except Exception as exc:  # noqa: BLE001 - classified for user
            category = self._show_error(
                exc, "posts download", f"{label} failed: ", warn=True,
            )
            stats["failed"].append((post, shortcode))
            if category in self._POSTS_HARD_STOP:
                return "hard_stop"
            return "failed"
        checks = verify_new_files(target, stats["snapshot"])
        stats["snapshot"] = directory_snapshot(target)
        new_verified = [c for c in checks if c["verified"]]
        for check in checks:
            # Caption/metadata sidecars are expected output, not
            # a verification failure worth warning about.
            if not check["verified"] and Path(
                check["name"]
            ).suffix.lower() in MEDIA_SUFFIXES:
                stats["unverified"].append(check)
        self._count_verified(stats, verified_existing + new_verified)
        elapsed = time.monotonic() - started
        total_verified = len(verified_existing) + len(new_verified)
        complete = (
            total_verified >= expected
            if expected is not None else total_verified >= 1
        )
        if not complete:
            # Never claim a download that produced no verified
            # media (or only part of a carousel), whatever the
            # library reported: an existing empty, corrupt or
            # truncated file can block the real download.
            if expected is not None and total_verified:
                detail = (
                    f"only {total_verified} of {expected} media "
                    "file(s) verified"
                )
            elif result is False:
                detail = (
                    "an existing file did not pass verification; "
                    "remove it manually to download this post again"
                )
            else:
                detail = "no verified media file was saved"
            ui.warn(f"{label} not downloaded - {detail}.")
            stats["failed"].append((post, shortcode))
            return "failed"
        is_video, _ = safe_attr(post, "is_video", False)
        date_utc, _ = safe_attr(post, "date_utc", "")
        kind = "Reel/Video" if is_video else "Photo"
        if expected is not None and expected > 1:
            kind = f"Carousel ({expected} media)"
        ui.success(
            f"{label} downloaded: {kind} - {date_utc or ''} "
            f"({elapsed:.1f}s elapsed)"
        )
        return "downloaded"

    def download_posts(self) -> None:
        username = ui.ask_username(self.input)
        if not username:
            return
        limit = self._ask_posts_limit()
        ui.info(f"Fetching @{username} ...")
        profile = self.get_profile(username)
        if profile is None:
            return
        data = profile_to_dict(profile)
        private_known = "is_private" not in data["unavailable_fields"]
        logged_in = self.session.is_logged_in
        if data["is_private"] and private_known:
            access = (
                "Private - logged in (account must follow it)"
                if logged_in else "Private - login required"
            )
        elif private_known:
            access = "Public"
        else:
            access = "Unknown (restricted)"
        try:
            folder = user_output_dir(self.report_dir, username)
            target = confined_path(folder, "posts")
        except (OSError, ValueError) as exc:
            # Report dir is a file, or a symlinked user folder
            # escapes it: report a stable code, never raise out
            # of the handler.
            self._show_error(exc, "posts download")
            return
        existing_count = (
            len(directory_snapshot(target)) if target.is_dir() else 0
        )
        login_state = "Not logged in"
        if logged_in:
            who = self.session.logged_in_as
            login_state = f"Logged in as @{who}" if who else "Logged in"
        ui.show_key_values(
            "Download Posts / Reels - Pre-flight",
            [
                ("Account", f"@{username}"),
                ("Requested", f"latest {limit} post(s) (max 50)"),
                ("Destination", f"{target}/"),
                ("Login", login_state),
                ("Access", access),
                ("Existing files", str(existing_count)),
            ],
            subtitle=(
                "Already-verified posts are skipped after a "
                "structure and SHA-256 check; progress "
                "counts posts, not bytes."
            ),
        )
        if data["is_private"] and private_known and not logged_in:
            ui.error(
                "[IE-2003] Private account - log in with an account "
                "that follows it."
            )
            ui.plain(
                "  Next: Log in with option [7] using an account "
                "that follows this profile.", "grey70",
            )
            return
        while True:
            answer = self.input(
                "[?] Start download? (Enter = yes, n = cancel): "
            ).strip().lower()
            if answer in ("", "y", "yes"):
                break
            if answer in ("n", "no", "cancel"):
                ui.status_line("cancelled", "Download cancelled.")
                return
            ui.error(
                "[IE-1003] Invalid choice. Press Enter to start "
                "or n to cancel."
            )
        try:
            target.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            self._show_error(exc, "posts download")
            return
        stats: Dict[str, Any] = {
            "snapshot": directory_snapshot(target),
            "verified_files": 0,
            "verified_bytes": 0,
            "unverified": [],
            "failed": [],
        }
        started = time.monotonic()
        processed = 0
        downloaded = 0
        skipped = 0
        stopped_early = False
        hard_stop = False
        interrupted = False
        ui.info(f"Downloading latest {limit} post(s) ...")
        try:
            for post in profile.get_posts():
                if processed >= limit:
                    break
                processed += 1
                outcome = self._attempt_post(
                    post, target, stats,
                    f"Post {processed}/{limit}", started,
                )
                if outcome == "downloaded":
                    downloaded += 1
                elif outcome == "skipped":
                    skipped += 1
                elif outcome == "hard_stop":
                    hard_stop = True
                    stopped_early = True
                    break
        except KeyboardInterrupt:
            interrupted = True
            stopped_early = True
        except Exception as exc:  # noqa: BLE001 - mapped for the user
            stopped_early = True
            category = self._show_error(exc, "posts download")
            hard_stop = category in self._POSTS_HARD_STOP
        # One user-confirmed retry round for failed posts only,
        # reusing the post objects already fetched in this run.
        if stats["failed"] and not hard_stop and not interrupted:
            answer = self.input(
                f"[?] Retry {len(stats['failed'])} failed post(s) "
                "once? (y/N): "
            ).strip().lower()
            if answer in ("y", "yes"):
                retrying = stats["failed"]
                stats["failed"] = []
                for index, (post, _code) in enumerate(retrying, 1):
                    try:
                        outcome = self._attempt_post(
                            post, target, stats,
                            f"Retry {index}/{len(retrying)}", started,
                        )
                    except KeyboardInterrupt:
                        interrupted = True
                        stopped_early = True
                        stats["failed"].extend(retrying[index - 1:])
                        break
                    if outcome == "downloaded":
                        downloaded += 1
                    elif outcome == "skipped":
                        skipped += 1
                    elif outcome == "hard_stop":
                        hard_stop = True
                        stopped_early = True
                        stats["failed"].extend(retrying[index:])
                        break
        elapsed = time.monotonic() - started
        failed_count = len(stats["failed"])
        verified = stats["verified_files"]
        if interrupted:
            ui.status_line(
                "cancelled",
                f"Stopped early: {downloaded} post(s) saved in "
                f"{target}/ ({verified} file(s) "
                "integrity-verified)",
            )
        elif stopped_early:
            ui.warn(
                f"Stopped early: {downloaded} post(s) saved in "
                f"{target}/ ({verified} file(s) "
                "integrity-verified)"
            )
        elif downloaded or skipped:
            ui.success(
                f"Done: {downloaded} post(s) saved in {target}/ "
                f"({verified} file(s) integrity-verified)"
            )
        elif failed_count:
            ui.warn(
                f"No posts were downloaded: {failed_count} "
                "post(s) failed. See the error above and retry."
            )
        else:
            ui.empty_state(
                "No posts were downloaded.",
                "The account may have no public posts, or access "
                "may require a login with option [7].",
            )
        if processed or failed_count:
            rate = (
                f" | {processed / elapsed * 60:.1f} posts/min"
                if elapsed >= 1 and processed else ""
            )
            ui.info(
                f"Summary: {downloaded} downloaded, {skipped} "
                f"skipped (already verified), {failed_count} "
                f"failed | {verified} verified file(s), "
                f"{self._format_bytes(stats['verified_bytes'])} | "
                f"{processed}/{limit} processed | "
                f"{elapsed:.1f}s elapsed{rate}"
            )
        if stats["failed"]:
            codes = ", ".join(
                code or "unknown" for _post, code in stats["failed"]
            )
            ui.warn(f"Failed post shortcode(s): {codes}")
        seen_unverified = set()
        for check in stats["unverified"]:
            key = (check["name"], check["reason"])
            if key in seen_unverified:
                continue
            seen_unverified.add(key)
            ui.warn(
                f"Unverified file: {check['name']} "
                f"({check['reason']})"
            )

    # -- module 4: stories ----------------------------------------------
    # Same hard-stop policy as posts: a refusal category ends the
    # run at once instead of repeating requests.
    _STORIES_HARD_STOP = _POSTS_HARD_STOP
    _STORIES_CAP = 100

    def _ask_story_scope(self) -> Optional[str]:
        """Story scope: blank/1 active, 2 highlights, 3 both."""
        while True:
            raw = self.input(
                "[?] Download [1] Active stories, [2] Highlights, "
                "[3] Both (blank = 1, n = cancel): "
            ).strip().lower()
            if len(raw) <= 2 and raw.isdecimal():
                # Any script's decimal digits count, so a phone
                # keyboard in another language still works.
                raw = str(int(raw))
            if raw in ("", "1", "active", "stories"):
                return "active"
            if raw in ("2", "highlights", "highlight"):
                return "highlights"
            if raw in ("3", "both"):
                return "both"
            if raw in ("n", "no", "cancel"):
                ui.status_line("cancelled", "Download cancelled.")
                return None
            ui.error(
                "[IE-1003] Invalid choice. Enter 1 for active "
                "stories, 2 for highlights, 3 for both, or n to "
                "cancel."
            )

    def _story_identity(
        self, item: Any
    ) -> Tuple[str, List[str], List[str]]:
        """Stable label, filename stems and name tokens for an item.

        Only filename-safe, bounded identity values are used: a
        real shortcode is short and filename-safe and a media ID
        is decimal digits. Anything else is untrusted noise,
        never a match token or a value to print back.
        """
        raw_code, _ = safe_attr(item, "shortcode", "")
        shortcode = str(raw_code or "")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", shortcode):
            shortcode = ""
        raw_mediaid, _ = safe_attr(item, "mediaid", "")
        mediaid = ""
        if isinstance(raw_mediaid, bool):
            mediaid = ""
        elif isinstance(raw_mediaid, int):
            if 0 < raw_mediaid < 10 ** 32:
                mediaid = str(raw_mediaid)
        else:
            text = str(raw_mediaid or "").strip()
            if len(text) <= 32 and text.isdecimal():
                mediaid = str(int(text)) if int(text) else ""
        label = shortcode or mediaid or "unknown item"
        stems: List[str] = []
        date_utc, _ = safe_attr(item, "date_utc", None)
        if isinstance(date_utc, datetime):
            stems.append(date_utc.strftime("%Y-%m-%d_%H-%M-%S_UTC"))
        try:
            formatted = self.session.loader.format_filename(item)
        except Exception:  # noqa: BLE001 - stem hint only
            formatted = None
        if isinstance(formatted, str) and formatted:
            stem = Path(formatted).stem
            if stem and len(stem) <= 255 and stem not in stems:
                stems.append(stem)
        tokens = [token for token in (shortcode, mediaid) if token]
        return label, stems, tokens

    @staticmethod
    def _claim_story_file(
        stats: Dict[str, Any], target: Path,
        checks: List[Dict[str, Any]],
    ) -> Optional[Dict[str, Any]]:
        """Claim one verified file for one story item.

        The session loader saves exactly one media file per
        story item (video thumbnails and metadata are off), so
        one item claims one file: a file already claimed by an
        earlier item in this run is never counted twice and
        never makes a different item look downloaded.
        """
        claimed = stats.setdefault("claimed_files", set())
        for check in checks:
            key = (str(target), check["name"])
            if key in claimed:
                continue
            claimed.add(key)
            stats["verified_files"] += 1
            stats["verified_bytes"] += check["size_bytes"]
            return check
        return None

    def _attempt_story_item(
        self, item: Any, target: Path, stats: Dict[str, Any],
        label: str, started: float,
    ) -> str:
        """Download one story item, or skip it when already verified.

        Returns "downloaded", "skipped", "failed" or "hard_stop".
        Existing files are only read for verification, never
        deleted or overwritten by this tool. A verified file
        already claimed by an earlier item in this run does not
        skip a different item (two items can share one filename
        stem), and the same item listed twice is skipped without
        counting its file again.
        """
        identity, stems, tokens = self._story_identity(item)
        elapsed = time.monotonic() - started
        identity_key = (str(target), tuple(tokens)) if tokens else None
        done = stats.setdefault("done_identities", set())
        if identity_key is not None and identity_key in done:
            ui.info(
                f"{label} skipped - already verified "
                f"(duplicate item, {elapsed:.1f}s elapsed)"
            )
            return "skipped"
        existing = find_post_media(target, stems=stems, tokens=tokens)
        verified_existing = [c for c in existing if c["verified"]]
        for check in existing:
            if not check["verified"]:
                stats["unverified"].append((str(target), check))
        claimed_check = self._claim_story_file(
            stats, target, verified_existing
        )
        if claimed_check is not None:
            if identity_key is not None:
                done.add(identity_key)
            ui.info(
                f"{label} skipped - already verified "
                f"(1 file(s), "
                f"{self._format_bytes(claimed_check['size_bytes'])}, "
                f"{elapsed:.1f}s elapsed)"
            )
            return "skipped"
        try:
            self.session.loader.download_storyitem(
                item, target=str(target)
            )
        except KeyboardInterrupt:
            raise
        except Exception as exc:  # noqa: BLE001 - classified for user
            category = self._show_error(
                exc, "stories download", f"{label} failed: ", warn=True,
            )
            stats["failed"].append(identity)
            if category in self._STORIES_HARD_STOP:
                return "hard_stop"
            return "failed"
        checks = find_post_media(target, stems=stems, tokens=tokens)
        verified = [c for c in checks if c["verified"]]
        claimed = stats.setdefault("claimed_files", set())
        if not any(
            (str(target), c["name"]) not in claimed for c in verified
        ):
            # Filename pattern may differ from the identity hints;
            # fall back to media files added since the snapshot,
            # integrity-checked by structure and SHA-256. Files
            # already claimed by an earlier item never count.
            snapshot = stats["snapshots"].get(str(target), {})
            for check in verify_new_files(target, snapshot):
                if check["name"] in {
                    c["name"] for c in checks
                }:
                    continue
                if Path(check["name"]).suffix.lower() in MEDIA_SUFFIXES:
                    checks.append(check)
                    if check["verified"]:
                        verified.append(check)
        stats["snapshots"][str(target)] = directory_snapshot(target)
        for check in checks:
            if not check["verified"]:
                stats["unverified"].append((str(target), check))
        elapsed = time.monotonic() - started
        claimed_check = self._claim_story_file(stats, target, verified)
        if claimed_check is None:
            # Never claim a download that produced no new verified
            # media file, whatever the library reported: an
            # existing unverified file, or a verified file that
            # belongs to an earlier item, can block the save.
            ui.warn(
                f"{label} not downloaded - no new verified media "
                "file was saved; an existing file may need "
                "manual removal before retrying."
            )
            stats["failed"].append(identity)
            return "failed"
        if identity_key is not None:
            done.add(identity_key)
        is_video, _ = safe_attr(item, "is_video", False)
        kind = "Video" if is_video else "Photo"
        ui.success(
            f"{label} downloaded: {kind} ({elapsed:.1f}s elapsed)"
        )
        return "downloaded"

    def _collect_story_containers(
        self, section: str, userid: int, budget: int,
    ) -> Tuple[List[Any], Optional[int], Optional[Exception]]:
        """Story/highlight containers, known total, collect error.

        Collection is bounded by the remaining item budget (and a
        container cap) so a long highlight list is never walked
        without limit. The total is ``None`` when any container
        does not report a trustworthy item count. Containers
        collected before a mid-list failure are returned with
        the error instead of being discarded, so the caller can
        still process them when the failure is not a hard stop.
        """
        loader = self.session.loader
        containers: List[Any] = []
        total = 0
        total_known = True
        try:
            if section == "active":
                iterator = loader.get_stories(userids=[userid])
            else:
                iterator = loader.get_highlights(userid)
            for container in iterator:
                containers.append(container)
                raw_count, category = safe_attr(
                    container, "itemcount", None
                )
                if (
                    category is None
                    and isinstance(raw_count, int)
                    and not isinstance(raw_count, bool)
                    and raw_count >= 0
                ):
                    total += raw_count
                else:
                    total_known = False
                if total_known and total >= budget:
                    break
                if len(containers) >= self._STORIES_CAP:
                    total_known = False
                    break
        except KeyboardInterrupt:
            raise
        except Exception as exc:  # noqa: BLE001 - classified by caller
            return containers, None, exc
        return containers, (total if total_known else None), None

    def download_stories(self) -> None:
        username = ui.ask_username(self.input)
        if not username:
            return
        ui.info(f"Fetching @{username} ...")
        profile = self.get_profile(username)
        if profile is None:
            return
        scope = self._ask_story_scope()
        if scope is None:
            return
        if not self.session.is_logged_in:
            ui.warn(
                "Stories need a login with an account that can "
                "view them."
            )
            if not self.ensure_login():
                ui.error(
                    "[IE-2002] Stories need a login - log in with "
                    "option [7] using your own account, then retry."
                )
                return
        data = profile_to_dict(profile)
        if data["userid"] is None:
            category = (data.get("unavailable_fields") or {}).get(
                "userid", "unavailable"
            )
            code = error_info(category).code
            note = self._unavailable_note(data, "userid")
            ui.error(
                f"[{code}] User ID {note.lower()} - cannot fetch "
                "stories."
                if note
                else f"[{code}] User ID unavailable - cannot fetch "
                "stories."
            )
            return
        try:
            folder = user_output_dir(self.report_dir, username)
            sections: List[Tuple[str, str, Path]] = []
            if scope in ("active", "both"):
                sections.append(
                    ("active", "Story", confined_path(folder, "stories"))
                )
            if scope in ("highlights", "both"):
                sections.append((
                    "highlights", "Highlight",
                    confined_path(folder, "highlights"),
                ))
        except (OSError, ValueError) as exc:
            # Report dir is a file, or a symlinked user folder
            # escapes it: report a stable code, never raise out
            # of the handler.
            self._show_error(exc, "stories download")
            return
        scope_label = {
            "active": "Active stories",
            "highlights": "Highlights",
            "both": "Active stories + highlights",
        }[scope]
        private_known = "is_private" not in data["unavailable_fields"]
        if data["is_private"] and private_known:
            access = "Private - logged in (account must follow it)"
        elif private_known:
            access = "Public"
        else:
            access = "Unknown (restricted)"
        who = self.session.logged_in_as
        login_state = f"Logged in as @{who}" if who else "Logged in"
        existing_count = sum(
            len(directory_snapshot(target))
            for _name, _label, target in sections
            if target.is_dir()
        )
        ui.show_key_values(
            "Download Stories - Pre-flight",
            [
                ("Account", f"@{username}"),
                ("Scope", scope_label),
                (
                    "Destination",
                    ", ".join(f"{target}/" for _n, _l, target in sections),
                ),
                ("Login", login_state),
                ("Access", access),
                ("Safety cap", f"{self._STORIES_CAP} item(s)"),
                ("Existing files", str(existing_count)),
            ],
            subtitle=(
                "Already-verified items are skipped after a "
                "structure and SHA-256 check; progress counts "
                "items, not bytes."
            ),
        )
        while True:
            answer = self.input(
                "[?] Start download? (Enter = yes, n = cancel): "
            ).strip().lower()
            if answer in ("", "y", "yes"):
                break
            if answer in ("n", "no", "cancel"):
                ui.status_line("cancelled", "Download cancelled.")
                return
            ui.error(
                "[IE-1003] Invalid choice. Press Enter to start "
                "or n to cancel."
            )
        try:
            for _name, _label, target in sections:
                target.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            self._show_error(exc, "stories download")
            return
        stats: Dict[str, Any] = {
            "snapshots": {
                str(target): directory_snapshot(target)
                for _name, _label, target in sections
            },
            "verified_files": 0,
            "verified_bytes": 0,
            "unverified": [],
            "failed": [],
            "claimed_files": set(),
            "done_identities": set(),
        }
        started = time.monotonic()
        seen = 0
        downloaded = 0
        skipped = 0
        stopped_early = False
        hard_stop = False
        interrupted = False
        capped = False
        ui.info(f"Fetching {scope_label.lower()} of @{username} ...")
        for section, section_label, target in sections:
            if hard_stop or interrupted or capped:
                break
            budget = self._STORIES_CAP - seen
            if budget <= 0:
                capped = True
                break
            try:
                containers, section_total, collect_error = (
                    self._collect_story_containers(
                        section, int(data["userid"]), budget,
                    )
                )
            except KeyboardInterrupt:
                interrupted = True
                stopped_early = True
                break
            if collect_error is not None:
                category = self._show_error(
                    collect_error, "stories download", warn=True,
                )
                if category in self._STORIES_HARD_STOP:
                    # A refusal category ends the run at once;
                    # collected containers are not downloaded
                    # after it.
                    hard_stop = True
                    stopped_early = True
                    break
                # Other list failures are reported and counted,
                # already-collected containers still process,
                # and the other scope section still runs.
                stats["failed"].append(f"{section} list")
            section_seen = 0
            denominator = (
                min(section_total, budget)
                if section_total is not None else None
            )
            for container in containers:
                if hard_stop or interrupted or capped:
                    break
                try:
                    items = container.get_items()
                    for item in items:
                        if seen >= self._STORIES_CAP:
                            capped = True
                            break
                        seen += 1
                        section_seen += 1
                        if (
                            denominator is not None
                            and 0 < section_seen <= denominator
                        ):
                            label = (
                                f"{section_label} item "
                                f"{section_seen}/{denominator}"
                            )
                        else:
                            label = (
                                f"{section_label} item "
                                f"{section_seen} so far"
                            )
                        outcome = self._attempt_story_item(
                            item, target, stats, label, started,
                        )
                        if outcome == "downloaded":
                            downloaded += 1
                        elif outcome == "skipped":
                            skipped += 1
                        elif outcome == "hard_stop":
                            hard_stop = True
                            stopped_early = True
                            break
                except KeyboardInterrupt:
                    interrupted = True
                    stopped_early = True
                    break
                except Exception as exc:  # noqa: BLE001 - classified
                    category = self._show_error(
                        exc, "stories download",
                        "Could not read story items: ", warn=True,
                    )
                    if category in self._STORIES_HARD_STOP:
                        hard_stop = True
                        stopped_early = True
                        break
                    stats["failed"].append(f"{section} list")
            if (
                section_total is not None
                and seen >= self._STORIES_CAP
                and section_seen < section_total
            ):
                capped = True
        if capped:
            ui.warn(
                f"Reached the safety cap of {self._STORIES_CAP} "
                "story items."
            )
        elapsed = time.monotonic() - started
        failed_count = len(stats["failed"])
        verified = stats["verified_files"]
        destinations = ", ".join(
            f"{target}/" for _name, _label, target in sections
        )
        if interrupted:
            ui.status_line(
                "cancelled",
                f"Stopped early: {downloaded} item(s) saved in "
                f"{destinations} ({verified} file(s) "
                "integrity-verified)",
            )
        elif stopped_early:
            ui.warn(
                f"Stopped early: {downloaded} item(s) saved in "
                f"{destinations} ({verified} file(s) "
                "integrity-verified)"
            )
        elif downloaded or skipped:
            ui.success(
                f"Done: {downloaded} item(s) saved in "
                f"{destinations} ({verified} file(s) "
                "integrity-verified)"
            )
        elif failed_count:
            ui.error(
                "No story items were downloaded - see the errors "
                "above."
            )
        elif scope == "active":
            ui.empty_state(
                "No active stories found for this user.",
                "Stories expire after 24 hours; the account may "
                "have none right now, or your login may not be "
                "able to view them.",
            )
        elif scope == "highlights":
            ui.empty_state(
                "No highlights found for this user.",
                "The account may have no highlights, or your "
                "login may not be able to view them.",
            )
        else:
            ui.empty_state(
                "No active stories or highlights found for this "
                "user.",
                "Stories expire after 24 hours; the account may "
                "have none right now, or your login may not be "
                "able to view them.",
            )
        if seen or failed_count:
            rate = (
                f" | {seen / elapsed * 60:.1f} items/min"
                if elapsed >= 1 and seen else ""
            )
            ui.info(
                f"Summary: {downloaded} downloaded, {skipped} "
                f"skipped (already verified), {failed_count} "
                f"failed | {verified} verified file(s), "
                f"{self._format_bytes(stats['verified_bytes'])} | "
                f"{elapsed:.1f}s elapsed{rate}"
            )
        if stats["failed"]:
            ui.warn(
                "Failed story item(s): "
                + ", ".join(stats["failed"])
            )
        seen_unverified = set()
        for target_name, check in stats["unverified"]:
            key = (target_name, check["name"], check["reason"])
            if key in seen_unverified:
                continue
            seen_unverified.add(key)
            ui.warn(
                f"Unverified file: {check['name']} "
                f"({check['reason']})"
            )

    # -- module 5: public contact analyzer ------------------------------
    def email_phone_extractor(self) -> None:
        """Analyze contacts the owner publicly listed (bio/link/captions).

        Only explicitly public text is processed; Instagram does not
        expose private email addresses or phone numbers here, and
        obscured text is never guessed or deobfuscated.
        """
        username = ui.ask_username(self.input)
        if not username:
            return
        ui.info(f"Fetching @{username} ...")
        profile = self.get_profile(username)
        if profile is None:
            return
        data = profile_to_dict(profile)
        self._warn_unavailable(data)
        ui.plain(
            "Scanning publicly listed contact info in the bio, "
            "external link and recent captions only.",
            "cyan",
        )
        contacts = extract_contacts(data["biography"], source="bio")
        contacts.extend(
            extract_contacts(data["external_url"], source="external link")
        )
        link_items = [
            {"url": link["url"], "source": "bio"}
            for link in extract_links(data["biography"])
        ]
        link_items.extend(
            {"url": link["url"], "source": "external link"}
            for link in extract_links(data["external_url"])
        )
        # Caption scan with measurable progress. ``scanned`` counts
        # captions actually read; ``skipped`` counts captions that
        # could not be read, grouped by reason (unavailable /
        # restricted / error). A rate-limit or login response stops
        # the scan at once and the result is labelled partial.
        limit = self.config.captions_scan_limit
        scanned = 0
        skipped_reasons: Dict[str, int] = {}
        partial = False
        stop_category = ""
        started = time.monotonic()
        if limit:
            ui.info(f"Reading latest captions (up to {limit}) ...")
            hard_stop = {
                "rate_limited", "login_required", "session_expired",
                "checkpoint", "private", "forbidden",
            }
            restricted = {"login_required", "private", "forbidden"}
            try:
                for post in profile.get_posts():
                    if scanned + sum(skipped_reasons.values()) >= limit:
                        break
                    caption, category = safe_attr(post, "caption", "")
                    if category is not None:
                        reason = (
                            "restricted" if category in restricted
                            else "unavailable"
                            if category in ("unavailable", "not_found")
                            else "error"
                        )
                        skipped_reasons[reason] = (
                            skipped_reasons.get(reason, 0) + 1
                        )
                        logger.warning(
                            "caption skipped (%s); continuing", category
                        )
                        if category in hard_stop:
                            partial = True
                            stop_category = category
                            info = error_info(category, module="caption scan")
                            ui.warn(
                                f"[{info.code}] Caption scan stopped "
                                f"early ({category}); results below "
                                "are partial."
                            )
                            ui.plain(f"  Next: {info.suggestion}", "grey70")
                            break
                    else:
                        contacts.extend(
                            extract_contacts(caption or "", source="caption")
                        )
                        link_items.extend(
                            {"url": link["url"], "source": "caption"}
                            for link in extract_links(caption or "")
                        )
                        scanned += 1
                    attempted = scanned + sum(skipped_reasons.values())
                    ui.plain(
                        f"  Caption {attempted}/{limit} checked "
                        f"({scanned} scanned)",
                        "cyan",
                    )
            except KeyboardInterrupt:
                partial = True
                stop_category = "interrupted"
                ui.warn(
                    "Caption scan interrupted; results below are partial."
                )
            except Exception as exc:  # noqa: BLE001 - bio results still valid
                partial = True
                stop_category = self._show_error(
                    exc, "caption scan", "Could not read all captions: ",
                    warn=True,
                )
                ui.warn("Caption results below are partial.")
        elapsed = time.monotonic() - started
        skipped = sum(skipped_reasons.values())
        # One number listed in national form in the bio and
        # international form in a caption is one contact whose
        # source names every place it was listed.
        contacts = merge_contacts(contacts)
        skipped_note = ""
        if skipped:
            skipped_note = " (" + ", ".join(
                f"{reason}: {count}"
                for reason, count in sorted(skipped_reasons.items())
            ) + ")"
        ui.plain(
            f"Captions: {scanned} scanned, {skipped} skipped"
            f"{skipped_note} - {elapsed:.1f}s elapsed"
            + (" - PARTIAL" if partial else ""),
            "cyan",
        )
        link_summary = analyze_links(link_items)
        if link_summary["links"]:
            ui.show_key_values(
                "Public link intelligence (never visited)",
                [
                    (
                        str(link["category"]),
                        f"{link['normalized']} "
                        f"[{', '.join(link['sources'])}]",
                    )
                    for link in link_summary["links"]
                ] + [
                    ("Unique links", str(link_summary["unique"])),
                    ("Duplicate links",
                     str(link_summary["duplicate_count"])),
                    ("Malformed links",
                     str(link_summary["malformed_count"])),
                ],
            )
        if contacts:
            ui.show_key_values(
                "Publicly listed contacts",
                [
                    (
                        c.kind,
                        f"{c.value}  [{c.confidence} - source: "
                        f"{c.source}] {c.reason}",
                    )
                    for c in contacts
                ],
            )
        else:
            ui.empty_state(
                "No publicly listed email or phone found.",
                "Only contact details listed in the public bio, "
                "external link or captions are reported.",
            )
        save_format = self._ask_save_format(("txt", "json", "csv"))
        try:
            folder = user_output_dir(self.report_dir, username)
            legacy_path = confined_path(folder, "emails_phones.txt")
            legacy_exists = legacy_path.exists()
        except (OSError, ValueError) as exc:
            self._show_error(exc, "public contact save")
            return
        if legacy_exists:
            ui.info(
                "Earlier emails_phones.txt found; it is left "
                "untouched and still readable in module [10]."
            )
        caption_scan = {
            "limit": limit,
            "scanned": scanned,
            "skipped": skipped,
            "skipped_reasons": dict(sorted(skipped_reasons.items())),
            "partial": partial,
            "stop_category": stop_category,
            "elapsed_seconds": round(elapsed, 3),
        }
        payload: Dict[str, Any] = {
            "contacts": [c.to_dict() for c in contacts],
            "link_intelligence": link_summary,
            "caption_scan": caption_scan,
            "unavailable_fields": data.get("unavailable_fields") or {},
            "scope": (
                "Contacts explicitly listed in the public bio, "
                "external link or recent captions only."
            ),
        }
        warnings = (
            ["Caption scan stopped early; caption results are partial."]
            if partial else []
        )
        envelope = build_report_envelope(
            "Public Contact Analysis",
            payload,
            target=f"@{username.lower()}",
            source="public bio, external link and recent captions",
            warnings=warnings,
            limitations=(
                "Only contact details the account owner explicitly "
                "listed in public text are reported, each with its "
                "source; private contact details are never accessed.",
                "Obscured or encoded contact text is reported only "
                "as written; it is never guessed or deobfuscated.",
                "Public links are categorized by rule and are "
                "never visited or resolved.",
            ),
        )
        try:
            out_path = unique_path(
                confined_path(folder, f"public_contacts.{save_format}")
            )
            if save_format == "json":
                atomic_write_text(
                    out_path,
                    render_json(
                        "Public Contact Analysis", payload, envelope
                    ),
                )
            elif save_format == "csv":
                atomic_write_text(
                    out_path,
                    render_csv(
                        "Public Contact Analysis", payload, envelope
                    ),
                )
            else:
                lines = [
                    "DARK IBRAHIM INSTA EYE - Publicly listed "
                    f"contacts for @{username}",
                    "Source: public bio, external link and recent "
                    "captions only.",
                    f"Captions: {scanned} scanned, {skipped} skipped"
                    f"{skipped_note}"
                    + (" - PARTIAL (scan stopped early)" if partial else ""),
                    "",
                ]
                for contact in contacts:
                    lines.append(
                        f"{contact.kind}: {contact.value} "
                        f"[{contact.confidence} - source: "
                        f"{contact.source}] {contact.reason}"
                    )
                if not contacts:
                    lines.append("None found")
                if link_summary["links"]:
                    lines.append("")
                    lines.append(
                        "Public links (categorized by rule, "
                        "never visited):"
                    )
                    for link in link_summary["links"]:
                        lines.append(
                            f"{link['category']}: {link['normalized']} "
                            f"[{', '.join(link['sources'])}]"
                        )
                write_lines(out_path, lines)
        except (OSError, ValueError) as exc:
            self._show_error(exc, "public contact save")
            return
        ui.success(f"Saved to {out_path}")


    # Accurate public name for module 5 (same implementation).
    public_contact_analyzer = email_phone_extractor

    # -- module 6: followers / following --------------------------------
    _FOLLOW_CAP_WARNING_THRESHOLD = 1000

    def _follower_default_cap(self) -> int:
        """Config default coerced/clamped to the 1-100000 range."""
        raw = self.config.follower_cap
        if isinstance(raw, bool):
            return 1000
        if isinstance(raw, int):
            value = raw
        else:
            text = str(raw).strip()
            if len(text) <= 10 and text.isdecimal():
                value = int(text)
            else:
                return 1000
        return max(1, min(value, 100000))

    def _ask_follower_cap(self) -> int:
        """Validated per-list cap: blank = config default.

        Typed values are never silently clamped: anything outside
        a whole number from 1 to 100000 is rejected and asked
        again. Decimal digits from any script count, so a phone
        keyboard in another language still works, and the length
        bound keeps a pasted digit flood from crashing int().
        """
        default = self._follower_default_cap()
        while True:
            raw = self.input(
                "[?] Max entries per list "
                f"(default {default}, max 100000): "
            ).strip()
            if not raw:
                return default
            value = (
                int(raw) if len(raw) <= 10 and raw.isdecimal() else 0
            )
            if 1 <= value <= 100000:
                return value
            ui.error(
                "[IE-1003] Invalid cap. Enter a whole number from "
                "1 to 100000, or blank for the default."
            )

    @staticmethod
    def _existing_follow_exports(
        folder: Path, kinds: List[str]
    ) -> Tuple[List[str], int]:
        """Existing module 6 exports: (first names, total count).

        Read-only and memory-bounded: the folder is streamed and
        only matching names are kept (capped), so a folder with
        very many files cannot bloat a low-memory phone.
        Directories are not exports and are not counted.
        """
        names: List[str] = []
        total = 0
        try:
            entries = os.scandir(folder)
        except OSError:
            return names, total
        with entries:
            for entry in entries:
                try:
                    if not (
                        entry.is_file(follow_symlinks=False)
                        or entry.is_symlink()
                    ):
                        continue
                except OSError:
                    continue
                name = entry.name
                stem, dot, suffix = name.rpartition(".")
                if not dot or suffix.lower() not in (
                    "txt", "json", "csv",
                ):
                    continue
                lowered = stem.lower()
                for kind in kinds:
                    numbered = (
                        lowered.startswith(kind + "_")
                        and lowered[len(kind) + 1:].isdigit()
                    )
                    if lowered == kind or numbered:
                        total += 1
                        if len(names) < 1000:
                            names.append(name)
                        break
        names.sort()
        return names, total

    @staticmethod
    def _checkpoint_summary(kind: str, state: Dict[str, Any]) -> str:
        status = state.get("status")
        if status == "valid":
            count = len(state.get("usernames") or [])
            text = (
                f"{kind}: {count} saved "
                f"(cap {state.get('cap')}, updated "
                f"{state.get('updated_at')})"
            )
            if state.get("stale"):
                text += (
                    f" - {state.get('age_days')} days old, "
                    "consider starting fresh"
                )
            return text
        if status == "missing":
            return f"{kind}: none"
        return f"{kind}: {status} - ignored"

    @staticmethod
    def _follow_rate_text(new_count: int, elapsed: float) -> str:
        if elapsed < 0.1:
            return "users/min n/a"
        return f"{new_count * 60 / elapsed:.0f} users/min"

    def followers_following(self) -> None:
        username = ui.ask_username(self.input)
        if not username:
            return
        if not self.session.is_logged_in:
            ui.warn("Follower lists need an Instagram login.")
            if not self.ensure_login():
                ui.error(
                    "[IE-2002] Follower lists need a login - log in "
                    "with option [7] using your own account, then retry."
                )
                ui.plain(
                    "  Next: Log in with option [7] using your own "
                    "account, then retry.",
                    "grey70",
                )
                return
        ui.info(f"Fetching @{username} ...")
        profile = self.get_profile(username)
        if profile is None:
            return
        which = ui.ask_choice(
            ["1", "2", "3"], self.input,
            "[1] Followers  [2] Following  [3] Both",
        )
        if which is None:
            return
        kinds = [
            kind for kind, wanted in (
                ("followers", which in ("1", "3")),
                ("following", which in ("2", "3")),
            ) if wanted
        ]
        cap = self._ask_follower_cap()
        data = profile_to_dict(profile)
        private_known = "is_private" not in data["unavailable_fields"]
        if data["is_private"] and private_known:
            access = "Private - logged in (account must follow it)"
        elif private_known:
            access = "Public"
        else:
            access = "Unknown (restricted)"
        who = self.session.logged_in_as
        login_state = f"Logged in as @{who}" if who else "Logged in"
        try:
            folder = confined_path(self.report_dir, username.lower())
        except (OSError, ValueError) as exc:
            self._show_error(exc, "followers/following list")
            return
        reported_counts: Dict[str, Optional[int]] = {}
        for kind in kinds:
            field = "followers" if kind == "followers" else "following"
            value = data.get(field)
            reported_counts[kind] = (
                value
                if isinstance(value, int)
                and not isinstance(value, bool)
                and value >= 0
                and field not in data["unavailable_fields"]
                else None
            )
        existing_exports, existing_total = (
            self._existing_follow_exports(folder, kinds)
        )
        checkpoint_states = {
            kind: load_follow_checkpoint(
                checkpoint_path(folder, kind), username, kind
            )
            for kind in kinds
        }
        existing_text = (
            f"{existing_total} file(s): "
            + ", ".join(existing_exports[:6])
            + (
                f", +{existing_total - 6} more"
                if existing_total > 6 else ""
            )
            if existing_total else "none"
        )
        reported_text = "; ".join(
            f"{kind}: "
            + (
                str(reported_counts[kind])
                if reported_counts[kind] is not None
                else "unknown"
            )
            for kind in kinds
        )
        ui.show_key_values(
            "Followers / Following List - Pre-flight",
            [
                ("Account", f"@{username}"),
                (
                    "List",
                    " + ".join(kind.capitalize() for kind in kinds),
                ),
                ("Cap", f"{cap} entries per list (max 100000)"),
                ("Reported", reported_text),
                ("Destination", f"{folder}/"),
                ("Login", login_state),
                ("Access", access),
                ("Existing exports", existing_text),
                (
                    "Checkpoint",
                    "; ".join(
                        self._checkpoint_summary(
                            kind, checkpoint_states[kind]
                        )
                        for kind in kinds
                    ),
                ),
            ],
            subtitle=(
                "Exports and checkpoints stay on this device; "
                "existing exports are never overwritten."
            ),
        )
        for kind in kinds:
            state = checkpoint_states[kind]
            if state["status"] in ("corrupted", "mismatch", "symlink"):
                ui.warn(
                    f"{kind.capitalize()} checkpoint ignored "
                    f"({state['reason']}); existing exports are "
                    "left untouched."
                )
            elif state["status"] == "valid" and state.get("stale"):
                ui.warn(
                    f"{kind.capitalize()} checkpoint is "
                    f"{state.get('age_days')} days old; resuming "
                    "merges that older list, starting fresh "
                    "collects the current one."
                )
            saved_count = len(state.get("usernames") or [])
            if state["status"] == "valid" and saved_count > cap:
                ui.warn(
                    f"{kind.capitalize()} checkpoint already "
                    f"holds {saved_count} usernames, more than "
                    f"the cap of {cap}; resuming exports them "
                    "in full without fetching."
                )
        if cap > self._FOLLOW_CAP_WARNING_THRESHOLD:
            ui.warn(
                f"Large cap: {cap} entries per list can take a "
                "long time and may reach Instagram rate limits. "
                "Progress is checkpointed locally for resume."
            )
        resume_decisions: Dict[str, bool] = {}
        for kind in kinds:
            state = checkpoint_states[kind]
            saved = state.get("usernames") or []
            if state["status"] != "valid" or not saved:
                resume_decisions[kind] = False
                continue
            while True:
                answer = self.input(
                    f"[?] Resume {kind} checkpoint with "
                    f"{len(saved)} username(s)? "
                    "(Enter = resume, n = start fresh): "
                ).strip().lower()
                if answer in ("", "y", "yes", "resume"):
                    resume_decisions[kind] = True
                    break
                if answer in ("n", "no", "fresh"):
                    resume_decisions[kind] = False
                    ui.warn(
                        f"Starting {kind} fresh; its checkpoint "
                        "will be replaced when fetching starts."
                    )
                    break
                ui.error(
                    "[IE-1003] Invalid choice. Press Enter to "
                    "resume or n to start fresh."
                )
        while True:
            answer = self.input(
                "[?] Start fetching? (Enter = yes, n = cancel): "
            ).strip().lower()
            if answer in ("", "y", "yes"):
                break
            if answer in ("n", "no", "cancel"):
                ui.status_line("cancelled", "Fetch cancelled.")
                return
            ui.error(
                "[IE-1003] Invalid choice. Press Enter to start "
                "or n to cancel."
            )
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            self._show_error(exc, "followers/following list")
            return

        results: List[Dict[str, Any]] = []
        skipped_kinds: List[str] = []
        for index, kind in enumerate(kinds):
            state = checkpoint_states[kind]
            resume = resume_decisions[kind]
            initial_names = (
                list(state.get("usernames") or []) if resume else []
            )
            checkpoint_duplicates = (
                int(state.get("duplicates_removed") or 0) if resume else 0
            )
            cp_path = checkpoint_path(folder, kind)
            checkpoint_available = state["status"] != "symlink"
            checkpoint_warned = False

            def write_checkpoint(
                names: List[str],
                _kind: str = kind,
                _path: Path = cp_path,
            ) -> bool:
                nonlocal checkpoint_warned
                if not checkpoint_available:
                    return False
                try:
                    write_follow_checkpoint(
                        _path, username, _kind, cap, names
                    )
                    return True
                except (OSError, ValueError) as exc:
                    if not checkpoint_warned:
                        checkpoint_warned = True
                        self._show_error(
                            exc, f"{_kind} checkpoint", warn=True
                        )
                        ui.warn(
                            f"{_kind.capitalize()} checkpoint is "
                            "unavailable for this run; collection "
                            "continues without resume protection."
                        )
                    return False

            checkpoint_saved = write_checkpoint(list(initial_names))
            if resume:
                ui.info(
                    f"Resuming {kind} with {len(initial_names)} "
                    f"checkpointed username(s) (cap {cap}) ..."
                )
            else:
                ui.info(f"Fetching {kind} (cap {cap}) ...")
            collected = self._collect_follow_list(
                profile,
                kind,
                cap,
                initial_names,
                checkpoint_writer=(
                    lambda names: write_checkpoint(names)
                ),
            )
            names = collected["names"]
            duplicates = (
                collected["duplicates_removed"] + checkpoint_duplicates
            )
            result: Dict[str, Any] = {
                "kind": kind,
                "count": len(names),
                "cap": cap,
                "duplicates_removed": duplicates,
                "skipped_invalid": collected["skipped_invalid"],
                "scanned": collected["scanned"],
                "reported_count": reported_counts[kind],
                "capped": collected["capped"],
                "resumed_count": collected["initial_count"],
                "new_count": collected["new_count"],
                "elapsed": collected["elapsed"],
                "paths": [],
                "checkpoint_saved": checkpoint_saved,
                "status": "partial",
            }
            if collected["complete"]:
                try:
                    paths = export_follow_list(
                        folder,
                        kind,
                        names,
                        metadata={
                            "target": username.lower(),
                            "cap": cap,
                            "partial": False,
                            "capped": collected["capped"],
                            "reported_count": reported_counts[kind],
                            "scanned": collected["scanned"],
                            "duplicates_removed": duplicates,
                            "resumed_count": collected["initial_count"],
                            "elapsed_seconds": round(
                                collected["elapsed"], 3
                            ),
                        },
                    )
                except (OSError, ValueError) as exc:
                    self._show_error(exc, f"{kind} export")
                    result["status"] = "export_failed"
                    result["checkpoint_saved"] = write_checkpoint(names)
                    if result["checkpoint_saved"]:
                        ui.warn(
                            f"{kind.capitalize()} checkpoint kept at "
                            f"{cp_path} for resume."
                        )
                    results.append(result)
                    skipped_kinds = kinds[index + 1:]
                    break
                result["status"] = "exported"
                result["paths"] = paths
                if checkpoint_available and not clear_follow_checkpoint(
                    cp_path
                ):
                    if cp_path.exists() or cp_path.is_symlink():
                        ui.warn(
                            f"{kind.capitalize()} checkpoint could "
                            "not be cleared after export; it may be "
                            "offered again next run."
                        )
                ui.success(
                    f"{len(names)} {kind} saved to "
                    + ", ".join(str(path) for path in paths)
                )
                reported = reported_counts[kind]
                if reported is not None and len(names) < reported:
                    if collected["capped"]:
                        ui.warn(
                            f"Stopped at the cap of {cap}; the "
                            f"profile reports {reported} {kind}."
                        )
                    elif len(names) < cap:
                        ui.warn(
                            f"The profile reports {reported} "
                            f"{kind}, but {len(names)} were "
                            "collected; counts can change and "
                            "some entries may not be visible to "
                            "this account."
                        )
                results.append(result)
                continue

            result["checkpoint_saved"] = write_checkpoint(names)
            category = collected["stop_category"]
            failure = collected["exception"]
            if failure is not None:
                category = self._show_error(
                    failure, f"{kind} fetch",
                    f"{kind} fetch stopped: ",
                )
            elif collected.get("scan_limited"):
                ui.warn(
                    f"{kind.capitalize()} fetch stopped after "
                    f"scanning {collected['scanned']} entries "
                    "without reaching the cap (too many "
                    "duplicate or invalid entries)."
                )
            elif category and category != "interrupted":
                info = error_info(category, module=f"{kind} fetch")
                ui.error(f"[{info.code}] {info.message}")
                ui.plain(f"  Next: {info.suggestion}", "grey70")
            elif collected["interrupted"]:
                ui.warn(f"{kind.capitalize()} fetch interrupted.")
            if result["checkpoint_saved"]:
                ui.warn(
                    f"PARTIAL {kind}: {len(names)} username(s) "
                    f"checkpointed at {cp_path}; resume next run."
                )
            else:
                ui.warn(
                    f"PARTIAL {kind}: {len(names)} username(s) "
                    "collected, but no checkpoint could be saved."
                )
            ui.warn("Existing exports were left untouched.")
            results.append(result)
            if collected["interrupted"] or category in self._POSTS_HARD_STOP:
                skipped_kinds = kinds[index + 1:]
                break

        for skipped in skipped_kinds:
            results.append({
                "kind": skipped,
                "count": 0,
                "cap": cap,
                "duplicates_removed": 0,
                "skipped_invalid": 0,
                "scanned": 0,
                "reported_count": reported_counts[skipped],
                "capped": False,
                "resumed_count": 0,
                "new_count": 0,
                "elapsed": 0.0,
                "paths": [],
                "checkpoint_saved": False,
                "status": "skipped",
            })

        for result in results:
            rate = self._follow_rate_text(
                result["new_count"], result["elapsed"]
            )
            detail = (
                f"{result['scanned']} scanned, "
                f"{result['duplicates_removed']} duplicate(s) removed, "
                f"{result['skipped_invalid']} invalid skipped, "
                f"{result['resumed_count']} resumed, "
                f"{result['elapsed']:.1f}s elapsed, {rate}"
            )
            label = result["kind"].capitalize()
            if result["status"] == "skipped":
                ui.warn(
                    f"Summary: {label} not fetched - the run "
                    "stopped before this list."
                )
            elif result["status"] == "exported":
                ui.info(
                    f"Summary: {label} {result['count']} exported "
                    f"(cap {result['cap']}); {detail}."
                )
            elif result["status"] == "export_failed":
                ui.warn(
                    f"Summary: {label} export failed with "
                    f"{result['count']} collected (cap "
                    f"{result['cap']}); {detail}."
                )
            else:
                kept = (
                    "collected and checkpointed"
                    if result["checkpoint_saved"]
                    else "collected, no checkpoint saved"
                )
                ui.warn(
                    f"Summary: {label} PARTIAL - "
                    f"{result['count']} {kept} "
                    f"(cap {result['cap']}); {detail}."
                )
        if results:
            ui.info(
                "Retention: exports and checkpoints stay on this "
                "device only. Delete them when no longer needed; "
                "you are responsible for lists you keep."
            )

    # -- module 7: login --------------------------------------------------
    def login_instagram(self) -> None:
        if not self._loader_ready():
            return
        status = self.session.session_status()
        if status["state"] == "logged_in":
            ui.success(self.session.status_line())
            answer = self.input("[?] Log out? (y/n): ").strip().lower()
            if answer in ("y", "yes"):
                ok, message = self.session.logout()
                (ui.warn if ok else ui.error)(message)
            return
        if status["state"] == "saved_unverified":
            ui.warn(self.session.status_line())
            choice = self.input(
                "[?] [1] Load saved session / log in  "
                "[2] Delete saved session  [blank] Cancel: "
            ).strip()
            if len(choice) == 1 and choice.isdecimal():
                # Any script's decimal digit counts, so a phone
                # keyboard in another language still works.
                choice = str(int(choice))
            if not choice:
                ui.info("Cancelled. Saved session left untouched.")
                return
            if choice == "2":
                ok, message = self.session.delete_saved_session(
                    str(status["username"])
                )
                (ui.success if ok else ui.error)(message)
                return
            if choice != "1":
                ui.error(
                    "[IE-1003] Invalid choice. Enter 1, 2, or "
                    "blank to cancel."
                )
                return
            ok, message = self.session.interactive_login(
                input_fn=self.input,
                username=str(status["username"]),
                notify_fn=ui.warn,
            )
            (ui.success if ok else ui.error)(message)
            return
        ui.warn("Not logged in.")
        ok, message = self.session.interactive_login(
            input_fn=self.input, notify_fn=ui.warn
        )
        (ui.success if ok else ui.error)(message)

    # -- module 8: advanced profile intelligence --------------------------
    def _partial_compare(
        self,
        first: str,
        second: str,
        profile_a: Optional[Any],
        error_a: Optional[ErrorInfo],
        profile_b: Optional[Any],
        error_b: Optional[ErrorInfo],
        second_not_fetched: bool = False,
    ) -> None:
        """Show and save a partial two-profile comparison.

        The side that loaded is shown in full; the unavailable
        side carries its stable error code and reason. No
        similarity verdict is produced from one side alone, and
        the anti-identity-claim note is preserved on screen and
        in every exported report.
        """
        def side(
            username: str,
            profile: Optional[Any],
            error: Optional[ErrorInfo],
            not_fetched: bool = False,
        ) -> Dict[str, Any]:
            if profile is not None:
                return {
                    "username": username,
                    "available": True,
                    "profile": profile_to_dict(profile),
                    "error": None,
                }
            if not_fetched:
                return {
                    "username": username,
                    "available": False,
                    "profile": None,
                    "error": {
                        "code": "",
                        "category": "not_fetched",
                        "message": (
                            "Not fetched: fetching stopped after the "
                            "first profile failed."
                        ),
                        "suggestion": "",
                    },
                }
            return {
                "username": username,
                "available": False,
                "profile": None,
                "error": error.to_dict() if error else None,
            }

        sides = {
            "first": side(first, profile_a, error_a),
            "second": side(
                second, profile_b, error_b,
                not_fetched=second_not_fetched,
            ),
        }
        result: Dict[str, Any] = {
            "partial": True,
            "profiles": sides,
            "comparison": {},
            "text_comparison": {},
            "similarity_note": SIMILARITY_NOTE,
            "note": (
                "Partial comparison: only one profile could be "
                "loaded, so no similarity verdict is given."
            ),
        }
        rows: List[Tuple[str, str]] = [
            ("Status", "PARTIAL - one profile unavailable"),
        ]
        for label, key in (("First", "first"), ("Second", "second")):
            info_side = sides[key]
            if info_side["available"]:
                data = info_side["profile"]
                rows.append((
                    f"{label} @{info_side['username']}",
                    "available",
                ))
                for field in (
                    "full_name", "followers", "following", "posts",
                    "is_private", "is_verified",
                    "is_business_account",
                ):
                    rows.append((
                        f"  {field}",
                        str(self._display(
                            data, field, str(data.get(field))
                        )),
                    ))
            else:
                error = info_side["error"] or {}
                code = f"[{error['code']}] " if error.get("code") else ""
                rows.append((
                    f"{label} @{info_side['username']}",
                    f"unavailable - {code}{error.get('message', '')}",
                ))
                if error.get("suggestion"):
                    rows.append(("  Next", str(error["suggestion"])))
        rows.append((
            "Similarity",
            "not compared - both profiles are needed for a verdict",
        ))
        rows.append(("Note", SIMILARITY_NOTE))
        ui.warn(
            "Partial comparison: one profile could not be loaded; "
            "showing the available side only."
        )
        ui.show_key_values(f"@{first} vs @{second} (partial)", rows)
        try:
            paths = generate_report(
                self.report_dir, first, f"compare-vs-{second}",
                result, formats=("txt", "json", "csv", "html"),
                source="public profiles",
                warnings=[
                    "Partial comparison: one profile was unavailable; "
                    "no similarity verdict is given."
                ],
                limitations=[SIMILARITY_NOTE],
            )
        except (OSError, ValueError) as exc:
            self._show_error(exc, "profile intelligence report", warn=True)
            return
        for path in paths:
            ui.success(f"Report saved: {path}")

    def profile_intelligence(self) -> None:
        choice = ui.ask_choice(
            ["1", "2", "3", "4"], self.input,
            "[1] Analyze profile  [2] Compare two profiles  "
            "[3] Snapshot changes  [4] Clear snapshot history",
        )
        if choice is None:
            return
        if choice == "1":
            username = ui.ask_username(self.input)
            if not username:
                return
            profile = self.get_profile(username)
            if profile is None:
                return
            analysis = analyze_profile(profile)
            data = analysis["profile"]
            self._warn_unavailable(data)
            bio = analysis["bio_analysis"]
            completeness = analysis["metadata_completeness"]
            link_summary = bio["link_intelligence"]
            rows = [
                ("Account type", str(analysis["account_type"])),
                ("Followers", fmt_num(data["followers"])),
                ("Following", fmt_num(data["following"])),
                ("Posts", fmt_num(data["posts"])),
                ("Follower/following ratio",
                 str(analysis["follower_following_ratio"])
                 if analysis["follower_following_ratio"] is not None
                 else "not available"),
                ("Bio words", str(bio["word_count"])),
                ("Public emails", str(len(bio["emails"]))),
                ("Public phones", str(len(bio["phones"]))),
                ("Public links", str(len(bio["links"]))),
                ("Link categories",
                 ", ".join(
                     f"{name}={count}"
                     for name, count in link_summary["by_category"].items()
                 ) or "none"),
                ("Metadata completeness",
                 f"{completeness['percent_available']}% available "
                 f"({completeness['available']}/"
                 f"{completeness['total_fields']} fields; "
                 f"{completeness['empty']} empty, "
                 f"{completeness['restricted']} restricted, "
                 f"{completeness['unavailable']} unavailable)"),
                ("Hashtags", ", ".join(bio["hashtags"]) or "none"),
                ("Mentions", ", ".join(bio["mentions"]) or "none"),
            ]
            if link_summary.get("truncated"):
                rows.append((
                    "Link scan",
                    f"first {link_summary['limit']} links analyzed; "
                    "more were present",
                ))
            for warning in analysis["consistency_warnings"]:
                rows.append(("Observation", str(warning["observation"])))
            ui.show_key_values(
                f"Profile intelligence @{data['username']}", rows
            )
            # Display first: a snapshot or report storage failure
            # must never discard the analysis already collected.
            if data["username"]:
                try:
                    save_snapshot(
                        self.report_dir, data,
                        self.config.snapshot_retention,
                    )
                except (OSError, ValueError) as exc:
                    self._show_error(
                        exc, "profile snapshot save", warn=True
                    )
            try:
                paths = generate_report(
                    self.report_dir, username, "profile-intelligence",
                    analysis, formats=("txt", "json", "html"),
                    source="public profile",
                    warnings=[
                        str(w["observation"])
                        for w in analysis["consistency_warnings"]
                    ],
                )
            except (OSError, ValueError) as exc:
                self._show_error(
                    exc, "profile intelligence report", warn=True
                )
                return
            for path in paths:
                ui.success(f"Report saved: {path}")
        elif choice == "2":
            first = ui.ask_username(self.input, "First username")
            second = ui.ask_username(self.input, "Second username")
            if not first or not second:
                return
            if first.casefold() == second.casefold():
                ui.warn(
                    "Both usernames are the same account; nothing "
                    "was fetched. Use Snapshot changes to compare "
                    "this account over time."
                )
                return
            profile_a, error_a = self._fetch_profile(first)
            if (
                profile_a is None
                and error_a is not None
                and error_a.category in self._FETCH_HARD_STOPS
            ):
                # Rate-limit/login/session/checkpoint: stop here,
                # never fetch around it. The loaded side is none,
                # so this is a partial result with the reason.
                self._partial_compare(
                    first, second, None, error_a, None, None,
                    second_not_fetched=True,
                )
                return
            profile_b, error_b = self._fetch_profile(second)
            if profile_a is None or profile_b is None:
                if profile_a is None and profile_b is None:
                    for username, error in (
                        (first, error_a), (second, error_b)
                    ):
                        if error is not None:
                            ui.error(
                                f"@{username}: [{error.code}] "
                                f"{error.message}"
                            )
                    ui.warn(
                        "Neither profile could be loaded; "
                        "nothing to compare."
                    )
                    ui.plain(f"Note: {SIMILARITY_NOTE}", "grey70")
                    return
                self._partial_compare(
                    first, second,
                    profile_a, error_a, profile_b, error_b,
                )
                return
            result = compare_profiles(profile_a, profile_b)
            unavailable = result.get("unavailable_fields") or {}

            def side_value(side: str, field: str, value: Any) -> str:
                category = (unavailable.get(side) or {}).get(field)
                if category:
                    return f"unavailable ({category})"
                return "N/A" if value is None else str(value)

            rows = [
                (
                    field,
                    f"{side_value('first', field, values['first'])}"
                    f"  vs  "
                    f"{side_value('second', field, values['second'])}",
                )
                for field, values in result["comparison"].items()
            ]
            deltas = result["deltas_second_minus_first"]
            for field in ("followers", "following", "posts"):
                if field in deltas:
                    first_value = result["comparison"][field]["first"]
                    delta = deltas[field]
                    percent = (
                        f" ({delta * 100.0 / first_value:+.1f}%)"
                        if isinstance(first_value, int) and first_value > 0
                        else ""
                    )
                    rows.append((
                        f"{field} delta",
                        f"{delta:+}{percent} (second - first)",
                    ))
                else:
                    rows.append((
                        f"{field} delta",
                        "not available - both counts are needed",
                    ))
            if result.get("same_account"):
                rows.append((
                    "Same account",
                    "both profiles resolve to the same account",
                ))
            for field, verdict in result["text_comparison"].items():
                similarity = verdict["similarity"]
                rows.append((
                    f"{field} match",
                    f"{verdict['status']}"
                    + (f" (similarity {similarity})"
                       if similarity is not None else "")
                    + (" (long text bounded)"
                       if verdict.get("truncated") else ""),
                ))
            rows.append(("Note", str(result["similarity_note"])))
            ui.show_key_values(f"@{first} vs @{second}", rows)
            try:
                paths = generate_report(
                    self.report_dir, first, f"compare-vs-{second}",
                    result, formats=("txt", "json", "csv", "html"),
                    source="public profiles",
                    limitations=[str(result["similarity_note"])],
                )
            except (OSError, ValueError) as exc:
                self._show_error(
                    exc, "profile intelligence report", warn=True
                )
                return
            for path in paths:
                ui.success(f"Report saved: {path}")
        elif choice == "3":
            username = ui.ask_username(self.input)
            if not username:
                return
            try:
                snapshots = list_snapshots(self.report_dir, username)
                trend = snapshot_completeness_trend(
                    self.report_dir, username
                )
                diff = latest_diff(self.report_dir, username)
            except (OSError, ValueError) as exc:
                self._show_error(exc, "snapshot history")
                return
            ui.plain(f"Snapshots stored: {len(snapshots)}", "cyan")
            trend_rows: List[Tuple[str, str]] = []
            for entry in trend:
                if entry["readable"]:
                    trend_rows.append((
                        f"Completeness {entry['captured_at']}",
                        f"{entry['percent_available']}% available "
                        f"({entry['available']}/"
                        f"{entry['total_fields']} tracked fields)",
                    ))
                else:
                    trend_rows.append((
                        f"Completeness {entry['captured_at']}",
                        "unreadable snapshot - no completeness "
                        "value claimed",
                    ))
            if diff is None:
                if trend_rows:
                    ui.show_key_values(
                        f"Snapshot completeness @{username}",
                        trend_rows,
                    )
                if len(snapshots) >= 2:
                    ui.warn(
                        "The latest snapshots could not be read "
                        "for a change diff; capture fresh "
                        "snapshots (module 1 or 8) to see changes."
                    )
                else:
                    ui.warn("Save at least two snapshots (module 1 or 8) to see changes.")
                return
            if diff.get("skipped_unreadable"):
                ui.warn(
                    f"Skipped {diff['skipped_unreadable']} unreadable "
                    "snapshot(s); showing the latest two readable "
                    "snapshots for this username."
                )
            rows = []
            for field, entry in diff["field_status"].items():
                if entry["status"] == "unchanged":
                    continue
                if entry["status"] == "changed":
                    delta = (
                        f" ({entry['delta']:+})" if "delta" in entry else ""
                    )
                    rows.append((
                        field,
                        f"changed: {entry['before']} -> "
                        f"{entry['after']}{delta}",
                    ))
                elif entry["status"] == "newly_unavailable":
                    rows.append((
                        field,
                        "newly unavailable "
                        f"({entry.get('unavailable_reason', 'unavailable')})"
                        " - not counted as a change",
                    ))
                elif entry["status"] == "newly_available":
                    rows.append((
                        field, f"newly available: {entry['after']}"
                    ))
                else:
                    rows.append((
                        field,
                        "missing evidence on both captures - "
                        "no change claim",
                    ))
            if not rows:
                ui.success(f"No changes between {diff['from']} and {diff['to']}.")
                if trend_rows:
                    ui.show_key_values(
                        f"Snapshot completeness @{username}",
                        trend_rows,
                    )
                return
            ui.show_key_values(
                f"Changes {diff['from']} -> {diff['to']}",
                rows + trend_rows,
            )
        else:
            username = ui.ask_username(self.input)
            if not username:
                return
            try:
                inventory = snapshot_inventory(
                    self.report_dir, username
                )
            except (OSError, ValueError) as exc:
                self._show_error(exc, "snapshot history")
                return
            if not inventory["count"]:
                ui.empty_state(f"No snapshots stored for @{username}.")
                return
            rows = [
                ("Username", f"@{username}"),
                ("Snapshots", str(inventory["count"])),
                (
                    "Total size",
                    f"{inventory['total_bytes']} bytes",
                ),
            ]
            display_limit = 20
            for entry in inventory["entries"][-display_limit:]:
                detail = (
                    f"{entry['filename']} - "
                    f"{entry['size_bytes']} bytes"
                )
                if entry["note"]:
                    detail += f" - {entry['note']}"
                rows.append((str(entry["captured_at"]), detail))
            hidden = inventory["count"] - display_limit
            if hidden > 0:
                rows.append((
                    "...",
                    f"and {hidden} older snapshot(s) included in "
                    "the count above",
                ))
            if inventory["truncated"]:
                rows.append((
                    "Note",
                    "listing bounded; count and deletion cover "
                    "every snapshot for this username",
                ))
            ui.show_key_values(
                f"Snapshots for @{username}", rows
            )
            answer = self.input(
                f"[?] Delete {inventory['count']} snapshot(s) for "
                f"@{username}? (y/N): "
            ).strip().lower()
            if answer not in ("y", "yes"):
                ui.warn("Snapshot history kept.")
                return
            try:
                removed = clear_snapshots(self.report_dir, username)
            except (OSError, ValueError) as exc:
                self._show_error(exc, "snapshot history")
                return
            if removed < inventory["count"]:
                ui.warn(
                    f"Deleted {removed} of {inventory['count']} "
                    f"snapshot(s) for @{username}; the rest "
                    "could not be removed."
                )
            else:
                ui.success(
                    f"Deleted {removed} snapshot(s) for @{username}."
                )

    # -- module 9: followers/following intelligence -----------------------
    @staticmethod
    def _list_preview_rows(
        label: str, detail: Dict[str, Any]
    ) -> List[Tuple[str, str]]:
        rows = [
            (f"{label} rows",
             f"{detail['format'].upper()}, "
             f"{detail['total_rows']}"),
            (f"{label} unique", str(detail["unique_entries"])),
            (f"{label} duplicates",
             str(detail["duplicate_entries"])),
            (f"{label} invalid",
             str(detail["invalid_entries"])),
        ]
        for reason, count in detail["invalid_reasons"].items():
            rows.append((f"  invalid: {reason}", str(count)))
        metadata = detail.get("metadata") or {}
        if metadata.get("list"):
            rows.append(
                (f"{label} file list", str(metadata["list"]))
            )
        for warning in detail.get("warnings") or []:
            rows.append(("  warning", str(warning)))
        return rows

    def follow_intelligence(self) -> None:
        ui.plain("Compare followers/following from files you provide; "
                 "everything stays on this device.", "cyan")
        ui.plain("Accepted: TXT one username per line (alice), CSV "
                 "with a username column, or JSON list / module [6] "
                 "export.", "grey70")
        ui.plain("Usernames compare case-insensitively; duplicates "
                 "and invalid rows are counted in the preview.",
                 "grey70")
        # File managers often paste paths wrapped in quotes.
        followers_path = self.input(
            "[?] Followers file path: "
        ).strip().strip("\"'")
        following_path = self.input(
            "[?] Following file path: "
        ).strip().strip("\"'")
        if not followers_path or not following_path:
            ui.error("[IE-1003] Both file paths are needed.")
            ui.plain("  Next: enter the followers file path and the "
                     "following file path, for example the exports "
                     "from module [6].", "grey70")
            return
        try:
            followers_detail = read_username_file_detailed(
                Path(followers_path)
            )
            following_detail = read_username_file_detailed(
                Path(following_path)
            )
        except ValueError as exc:
            ui.error(f"[IE-1003] Could not read list files: {exc}")
            ui.plain("  Next: check both paths and formats (TXT one "
                     "username per line, CSV username column, or "
                     "JSON list), then retry.", "grey70")
            return
        except OSError as exc:
            self._show_error(exc, "follow intelligence",
                             "Could not read list files: ")
            return
        ui.show_key_values(
            "List preview",
            self._list_preview_rows("Followers", followers_detail)
            + self._list_preview_rows("Following", following_detail),
        )
        # Honesty checks before the confirm: a swapped, identical
        # or empty list produces a confident-looking but wrong
        # comparison if it is not called out here.
        try:
            same_file = (
                Path(followers_path).expanduser().resolve()
                == Path(following_path).expanduser().resolve()
            )
        except OSError:
            same_file = followers_path == following_path
        if same_file:
            ui.warn(
                "Both paths point to the same file; every username "
                "will count as mutual."
            )
        for label, detail, expected in (
            ("Followers", followers_detail, "followers"),
            ("Following", following_detail, "following"),
        ):
            declared = (detail.get("metadata") or {}).get("list")
            if declared and declared != expected:
                ui.warn(
                    f"The {label.lower()} file declares itself a "
                    f"{declared} list; the two files may be swapped."
                )
            if not detail["unique_entries"]:
                ui.warn(
                    f"The {label.lower()} list has no valid "
                    "usernames."
                )
        if not followers_detail["unique_entries"] and \
                not following_detail["unique_entries"]:
            ui.error(
                "[IE-1003] Neither list contains a valid username; "
                "nothing to compare."
            )
            ui.plain(
                "  Next: check the file contents and formats, "
                "then retry.",
                "grey70",
            )
            return
        while True:
            answer = self.input(
                "[?] Compare these lists? (Enter = yes, n = cancel): "
            ).strip().lower()
            if answer in ("", "y", "yes"):
                break
            if answer in ("n", "no"):
                ui.warn("Comparison cancelled; nothing was saved.")
                return
            ui.error("[IE-1003] Enter yes, or n to cancel.")
        followers = followers_detail["usernames"]
        following = following_detail["usernames"]
        result = compare_follow_lists(followers, following)
        duplicates = {
            label: {
                "total_entries": detail["valid_entries"],
                "unique_entries": detail["unique_entries"],
                "duplicate_entries": detail["duplicate_entries"],
                "duplicates": detail["duplicates"],
            }
            for label, detail in (
                ("followers", followers_detail),
                ("following", following_detail),
            )
        }
        ui.show_key_values(
            "Followers / Following intelligence",
            [
                ("Followers", str(result["followers_count"])),
                ("Following", str(result["following_count"])),
                ("Mutual", str(result["mutual_count"])),
                ("Non-followers",
                 str(result["non_followers_count"])),
                ("Fans", str(result["fans_count"])),
                ("Duplicates (followers)",
                 str(followers_detail["duplicate_entries"])),
                ("Duplicates (following)",
                 str(following_detail["duplicate_entries"])),
                ("Invalid skipped (followers)",
                 str(followers_detail["invalid_entries"])),
                ("Invalid skipped (following)",
                 str(following_detail["invalid_entries"])),
            ],
            subtitle=(
                "Non-followers: you follow them, they don't follow "
                "back. Fans: they follow you, you don't follow back."
            ),
        )
        username = ui.ask_username(self.input, "Save reports under username")
        if not username:
            return
        written: List[Path] = []
        try:
            folder = user_output_dir(self.report_dir, username)
            for name in ("mutual", "non_followers", "fans"):
                for fmt in ("txt", "json", "csv"):
                    written.append(export_usernames(
                        unique_path(
                            confined_path(folder, f"{name}.{fmt}")
                        ),
                        result[name], fmt,  # type: ignore[arg-type]
                    ))
            inputs = {
                "followers": {
                    key: followers_detail[key]
                    for key in (
                        "format", "total_rows", "blank_rows",
                        "valid_entries", "unique_entries",
                        "duplicate_entries", "invalid_entries",
                        "invalid_reasons", "metadata", "warnings",
                    )
                },
                "following": {
                    key: following_detail[key]
                    for key in (
                        "format", "total_rows", "blank_rows",
                        "valid_entries", "unique_entries",
                        "duplicate_entries", "invalid_entries",
                        "invalid_reasons", "metadata", "warnings",
                    )
                },
            }
            paths = generate_report(
                self.report_dir, username, "follow-intelligence",
                {
                    "comparison": result,
                    "duplicates": duplicates,
                    "inputs": inputs,
                },
                formats=("txt", "json", "csv", "html"),
                source="local followers/following list files",
            )
        except (OSError, ValueError) as exc:
            # Never leave a partial export set behind to be
            # mistaken for a complete result.
            for written_path in written:
                try:
                    if written_path.is_file() and \
                            not written_path.is_symlink():
                        written_path.unlink()
                except OSError:
                    pass
            self._show_error(exc, "follow intelligence",
                             "Could not save reports: ")
            return
        for path in paths:
            ui.success(f"Report saved: {path}")
        total_duplicates = (
            followers_detail["duplicate_entries"]
            + following_detail["duplicate_entries"]
        )
        if not total_duplicates:
            return
        answer = self.input(
            "[?] Export the duplicate usernames list too? (y/N): "
        ).strip().lower()
        if answer not in ("y", "yes"):
            return
        save_format = self._ask_save_format(("txt", "json", "csv"))
        payload: Dict[str, Any] = {
            "followers_duplicates": followers_detail["duplicates"],
            "following_duplicates": following_detail["duplicates"],
            "followers_duplicate_entries":
                followers_detail["duplicate_entries"],
            "following_duplicate_entries":
                following_detail["duplicate_entries"],
        }
        envelope = build_report_envelope(
            "Duplicate Usernames",
            payload,
            target=f"@{username.lower()}",
            source="local followers/following list files",
            limitations=(
                "Duplicates are counted case-insensitively from the "
                "list files provided; the lists stay on this device.",
            ),
        )
        out_path = unique_path(
            confined_path(folder, f"duplicates.{save_format}")
        )
        try:
            if save_format == "json":
                atomic_write_text(
                    out_path,
                    render_json("Duplicate Usernames", payload, envelope),
                )
            elif save_format == "csv":
                atomic_write_text(
                    out_path,
                    render_csv("Duplicate Usernames", payload, envelope),
                )
            else:
                lines = [
                    "DARK IBRAHIM INSTA EYE - Duplicate usernames "
                    f"for @{username}",
                    "Counted case-insensitively from the list "
                    "files provided.",
                    "",
                    "Followers duplicates:",
                ]
                lines += [
                    f"{name} x{count}"
                    for name, count
                    in followers_detail["duplicates"].items()
                ] or ["(none)"]
                lines += ["", "Following duplicates:"]
                lines += [
                    f"{name} x{count}"
                    for name, count
                    in following_detail["duplicates"].items()
                ] or ["(none)"]
                atomic_write_text(out_path, "\n".join(lines) + "\n")
        except (OSError, ValueError) as exc:
            self._show_error(exc, "follow intelligence",
                             "Could not save duplicates list: ")
            return
        ui.success(f"Duplicates list saved: {out_path}")

    # -- module 10: report history ----------------------------------------
    _REPORT_PAGE_SIZE = 20

    def _show_report_listing(
        self,
        records: List[Dict[str, Any]],
        title: str,
        criteria: Dict[str, Any],
        skipped: int = 0,
        notes: Tuple[str, ...] = (),
    ) -> None:
        """Paginated report listing with optional listing export.

        Pages of 20 keep narrow phone terminals readable; ``n`` /
        ``p`` move between pages and blank or ``q`` finishes.
        Availability ``legacy`` marks reports created before
        availability metadata was recorded.
        """
        total = len(records)
        pages = max(
            1, (total + self._REPORT_PAGE_SIZE - 1)
            // self._REPORT_PAGE_SIZE,
        )
        page = 0
        while True:
            start = page * self._REPORT_PAGE_SIZE
            chunk = records[start:start + self._REPORT_PAGE_SIZE]
            subtitle = (
                f"Page {page + 1}/{pages} - {total} report(s), "
                "newest first. Availability: has_unavailable / "
                "complete / legacy (created before availability "
                "metadata was recorded)."
            )
            if skipped:
                subtitle += (
                    f" {skipped} unreadable report file(s) skipped."
                )
            for note in notes:
                subtitle += f" {note}"
            ui.show_key_values(
                title,
                [
                    (
                        str(start + index + 1),
                        f"{report_owner_label(record['username'])} "
                        f"{record['report_type']} "
                        f".{record['format']} "
                        f"[{record['availability']}] "
                        f"{record['path']}",
                    )
                    for index, record in enumerate(chunk)
                ],
                subtitle=subtitle,
            )
            if pages == 1:
                break
            while True:
                nav = self.input(
                    "[?] Page navigation (n=next, p=previous, "
                    "q/blank=done): "
                ).strip().lower()
                if nav in ("", "q", "quit"):
                    page = pages  # finished viewing
                    break
                if nav in ("n", "next"):
                    if page >= pages - 1:
                        ui.warn("Already on the last page.")
                        continue
                    page += 1
                    break
                if nav in ("p", "prev", "previous"):
                    if page <= 0:
                        ui.warn("Already on the first page.")
                        continue
                    page -= 1
                    break
                ui.error(
                    "[IE-1003] Invalid page navigation. Enter n "
                    "for next, p for previous, or q/blank to finish."
                )
            if page >= pages:
                break
        answer = self.input(
            "[?] Export this listing? (y/N): "
        ).strip().lower()
        if answer not in ("y", "yes"):
            return
        save_format = self._ask_save_format(("txt", "json"))
        payload = listing_payload(records, criteria)
        try:
            folder = Path(self.report_dir)
            folder.mkdir(parents=True, exist_ok=True)
            out_path = unique_path(
                confined_path(folder, f"report-listing.{save_format}")
            )
            if save_format == "json":
                warnings = tuple(
                    ([f"{skipped} unreadable report file(s) were "
                      "skipped."] if skipped else []) + list(notes)
                )
                envelope = build_report_envelope(
                    "Report listing",
                    payload,
                    target="report listing",
                    source="local report history",
                    warnings=warnings,
                    limitations=(
                        "Listing metadata only; report contents "
                        "are not included. Availability 'legacy' "
                        "means the report predates availability "
                        "metadata.",
                    ),
                )
                atomic_write_text(
                    out_path,
                    render_json("Report listing", payload, envelope),
                )
            else:
                atomic_write_text(
                    out_path, render_listing_txt(records, criteria)
                )
        except (OSError, ValueError) as exc:
            self._show_error(exc, "report history",
                             "Could not export listing: ")
            return
        ui.success(f"Listing exported: {out_path}")

    def report_history(self) -> None:
        choice = ui.ask_choice(
            ["1", "2", "3"], self.input,
            "[1] List reports  [2] Search reports  [3] Filter reports",
        )
        if choice is None:
            return
        inventory = report_inventory(self.report_dir)
        if inventory["base_status"] in ("not_directory", "unreadable"):
            ui.error(
                "[IE-6006] The report folder is unavailable; "
                "check the output directory setting and storage."
            )
            ui.plain(
                "  Next: choose a readable output folder in "
                "module [13], then retry.",
                "grey70",
            )
            return
        notes: List[str] = []
        if inventory["truncated"]:
            notes.append(
                "Scan stopped at the safety limit; older reports "
                "may not be shown."
            )
        criteria: Dict[str, Any] = {}
        if choice == "3":
            username = self.input(
                "[?] Username filter (blank = all): "
            ).strip()
            if username and username.lower() != "pasted-text":
                valid, parsed, _reasons = parse_profile_reference(
                    username
                )
                if valid:
                    username = parsed
            report_type = self.input(
                "[?] Report type filter (blank = all): "
            ).strip()
            fmt = self.input(
                "[?] Format filter txt/json/csv/html (blank = all): "
            ).strip()
            availability = self.input(
                "[?] Availability has_unavailable/complete/legacy "
                "(blank = all): "
            ).strip().lower()
            duplicates_raw = self.input(
                "[?] Duplicates only? (y/n): "
            ).strip().lower()
            if fmt and fmt.lower().lstrip(".") not in (
                "txt", "json", "csv", "html"
            ):
                ui.error(
                    "[IE-1003] Format filter must be txt, json, "
                    "csv or html (or blank for all)."
                )
                return
            if availability and availability not in (
                "has_unavailable", "complete", "legacy", "unknown"
            ):
                ui.error(
                    "[IE-1003] Availability filter must be "
                    "has_unavailable, complete or legacy "
                    "(or blank for all)."
                )
                return
            if duplicates_raw not in ("", "y", "yes", "n", "no"):
                ui.error(
                    "[IE-1003] Duplicates filter must be y or n."
                )
                return
            duplicates = duplicates_raw in ("y", "yes")
            criteria = {
                "username": username,
                "report_type": report_type,
                "format": fmt,
                "availability": availability,
                "duplicates_only": duplicates,
            }
            detail = filter_reports_detailed(
                self.report_dir,
                username=username,
                report_type=report_type,
                fmt=fmt,
                availability=availability,
                duplicates_only=duplicates,
                inventory=inventory,
            )
            records = detail["records"]
            if detail["duplicates_unchecked"]:
                notes.append(
                    f"{detail['duplicates_unchecked']} oversized "
                    "report(s) could not be checked for duplicates."
                )
            title = f"Filtered reports ({len(records)})"
            empty_message = "No reports match those filters."
        elif choice == "1":
            records = inventory["records"]
            title = f"Reports ({len(records)})"
            empty_message = "No reports found."
            if not records:
                hint = (
                    "Run module 1, 5 or 8 first to generate a report."
                )
                if inventory["skipped"]:
                    hint += (
                        f" {inventory['skipped']} unreadable report "
                        "file(s) were skipped."
                    )
                for note in notes:
                    hint += f" {note}"
                ui.empty_state(empty_message, hint)
                return
            self._show_report_listing(
                records, title, criteria,
                skipped=inventory["skipped"], notes=tuple(notes),
            )
            return
        else:
            keyword = self.input("[?] Search keyword: ").strip()
            if not keyword:
                ui.error(
                    "[IE-1003] Enter a search keyword, or use "
                    "[1] List reports to see everything."
                )
                return
            if len(keyword) > 200:
                ui.error(
                    "[IE-1003] Search keyword is too long "
                    "(maximum 200 characters)."
                )
                return
            criteria = {"keyword": keyword}
            detail = filter_reports_detailed(
                self.report_dir, keyword=keyword,
                inventory=inventory,
            )
            records = detail["records"]
            if detail["content_skipped"]:
                notes.append(
                    f"{detail['content_skipped']} oversized "
                    "report(s) were searched by name only."
                )
            title = f"Search results ({len(records)})"
            empty_message = "No reports match that keyword."
        skipped = inventory["skipped"]
        if not records:
            hint = "Local reports only; nothing was transmitted."
            if skipped:
                hint += (
                    f" {skipped} unreadable report file(s) were "
                    "skipped."
                )
            for note in notes:
                hint += f" {note}"
            ui.empty_state(empty_message, hint)
            return
        self._show_report_listing(
            records, title, criteria, skipped=skipped,
            notes=tuple(notes),
        )

    # -- module 11: username intelligence ---------------------------------
    @staticmethod
    def _format_similarity(value: float) -> str:
        """Show a threshold exactly, never rounded to a different one."""
        text = f"{value:.4f}".rstrip("0")
        if text.endswith("."):
            text += "00"
        elif len(text.rsplit(".", 1)[1]) == 1:
            text += "0"
        return text

    def _ask_similarity_threshold(self) -> float:
        """Ask for the minimum similarity score (blank = default).

        Scores run from 0.00 (no resemblance) to 1.00 (identical
        text); a percentage (80%), comma decimal (0,80) and digits
        from any phone keyboard are accepted. Invalid entries
        report [IE-1003] and reprompt, so a typo never silently
        widens or narrows the search.
        """
        while True:
            raw = self.input(
                "[?] Minimum similarity 0.00-1.00 "
                f"(blank = {DEFAULT_MIN_SIMILARITY:.2f}): "
            ).strip()
            if not raw:
                return DEFAULT_MIN_SIMILARITY
            value = parse_similarity_threshold(raw)
            if value is not None:
                return value
            ui.error(
                "[IE-1003] Enter a similarity from 0.00 to 1.00, "
                "for example 0.80 or 80%, or blank for "
                f"{DEFAULT_MIN_SIMILARITY:.2f}."
            )

    def username_intelligence(self) -> None:
        choice = ui.ask_choice(
            ["1", "2", "3"], self.input,
            "[1] Validate username  [2] Similar usernames from dataset  "
            "[3] Compare two usernames",
        )
        if choice is None:
            return
        if choice == "1":
            raw = self.input(
                "[?] Username or profile URL to validate: "
            )
            valid, name, reasons = parse_profile_reference(raw)
            if valid:
                ui.success(f"@{name} is a valid Instagram username format.")
                ui.plain(
                    "Format check only, done on this device; whether "
                    "the name is taken or available is not checked.",
                    "grey70",
                )
            else:
                code = (
                    "IE-1002"
                    if any("URL" in reason or "instagram.com" in reason
                           for reason in reasons)
                    else "IE-1001"
                )
                ui.error(f"[{code}] Invalid: " + "; ".join(reasons))
                if any(ord(char) > 127 for char in raw):
                    ui.plain(
                        "  Note: look-alike or non-English letters "
                        "are not part of the Instagram username "
                        "format, even when they look identical.",
                        "grey70",
                    )
                ui.plain(
                    "  Next: enter a username, @username or profile "
                    "URL, for example @dark.ibrahim.",
                    "grey70",
                )
        elif choice == "2":
            target = ui.ask_username(self.input, "Target username")
            if not target:
                return
            # File managers often paste paths wrapped in quotes.
            dataset = self.input(
                "[?] Dataset file path (TXT/CSV/JSON): "
            ).strip().strip("\"'")
            if not dataset:
                ui.error("[IE-1003] A dataset file path is needed.")
                ui.plain(
                    "  Next: enter the path of a TXT, CSV or JSON "
                    "username list on this device.",
                    "grey70",
                )
                return
            try:
                detail = read_username_file_detailed(Path(dataset))
            except ValueError as exc:
                ui.error(f"[IE-1003] Could not read dataset: {exc}")
                ui.plain(
                    "  Next: check the path and format (TXT one "
                    "username per line, CSV username column, or JSON "
                    "list), then retry.",
                    "grey70",
                )
                return
            except OSError as exc:
                self._show_error(exc, "username intelligence",
                                 "Could not read dataset: ")
                return
            ui.show_key_values(
                "Dataset preview",
                self._list_preview_rows("Dataset", detail),
                subtitle=(
                    "Local file only; duplicate and invalid rows "
                    "are counted above and skipped in the search."
                ),
            )
            note = (
                "Similarity is a text observation only; it does "
                "not prove the accounts belong to the same person."
            )
            if not detail["unique_entries"]:
                ui.empty_state(
                    "The dataset contains no valid usernames to "
                    "search.",
                    "Check the preview counts above, then retry "
                    "with a dataset of valid usernames. " + note,
                )
                return
            if detail["usernames"] == [target.lower()]:
                ui.empty_state(
                    "The dataset contains only the target "
                    "username itself.",
                    "Add other usernames to the dataset to search "
                    "for similar names. " + note,
                )
                return
            threshold = self._ask_similarity_threshold()
            matches, total_matches = similar_usernames_detailed(
                target,
                detail["usernames"],
                limit=20,
                min_similarity=threshold,
            )
            shown_threshold = self._format_similarity(threshold)
            if not matches:
                ui.empty_state(
                    "No similar usernames found in the dataset "
                    f"at similarity {shown_threshold} or above.",
                    "Try a lower minimum similarity, or a larger "
                    "dataset. " + note,
                )
                return
            ui.show_key_values(
                f"Similar to @{target}",
                [
                    (str(m["username"]),
                     f"similarity {m['similarity']} "
                     f"(edit distance {m['edit_distance']})")
                    for m in matches
                ],
                subtitle=(
                    f"Minimum similarity {shown_threshold}; "
                    f"showing {len(matches)} of "
                    f"{total_matches} match(es) from "
                    f"{detail['unique_entries']} unique dataset "
                    f"username(s). " + note
                ),
            )
        else:
            first = ui.ask_username(self.input, "First username")
            if not first:
                return
            second = ui.ask_username(self.input, "Second username")
            if not second:
                return
            result = compare_usernames(first, second)
            rows = [
                ("First", f"@{result['first']}"),
                ("Second", f"@{result['second']}"),
                ("First format valid", str(result["first_valid"])),
                ("Second format valid", str(result["second_valid"])),
                ("Similarity", str(result["similarity"])),
                ("Edit distance", str(result["edit_distance"])),
                ("Common prefix",
                 str(result["common_prefix"]) or "none"),
                ("Common suffix",
                 str(result["common_suffix"]) or "none"),
                ("Same length", str(result["same_length"])),
            ]
            if result["identical"]:
                rows.append(
                    ("Identical", "same username text "
                     "(case-insensitive)")
                )
            for label, key in (("First issues", "first_issues"),
                               ("Second issues", "second_issues")):
                issues = result[key]
                if issues:
                    rows.append((label, "; ".join(issues)))  # type: ignore[arg-type]
            ui.show_key_values(
                "Username comparison",
                rows,
                subtitle=(
                    "Similarity is a text observation only; it does "
                    "not prove the accounts belong to the same "
                    "person, and format validity says nothing about "
                    "whether a name is taken or available."
                ),
            )

    # -- module 12: public information analysis ---------------------------
    # Full public-text analysis: a public profile's bio + external
    # link, or public text the operator pastes. Module 5 is the
    # contacts-and-links view of a profile; module 8 is profile
    # analyze/compare/snapshots. Links are categorized from the
    # text only and are never visited or resolved.
    _PASTED_LINE_LIMIT = 500
    _PASTED_CHAR_LIMIT = 100_000

    def public_info_analysis(self) -> None:
        ui.plain(
            "Public Information Analysis: full public-text analysis "
            "of a profile bio + external link, or text you paste.",
            "cyan",
        )
        ui.plain(
            "For publicly listed contacts + links only use [5]; "
            "for profile analyze/compare/snapshots use [8]. "
            "Links are categorized, never visited.",
            "grey70",
        )
        choice = ui.ask_choice(
            ["1", "2"], self.input,
            "[1] Analyze a public profile  [2] Analyze pasted public text",
        )
        if choice is None:
            return
        warnings: List[str] = []
        if choice == "1":
            username = ui.ask_username(self.input)
            if not username:
                return
            profile = self.get_profile(username)
            if profile is None:
                return
            data = profile_to_dict(profile)
            self._warn_unavailable(data)
            analysis = analyze_bio(
                ui.sanitize_terminal_text(data["biography"]),
                ui.sanitize_terminal_text(data["external_url"]),
            )
            completeness = metadata_completeness(profile_fields(data))
            unavailable = data.get("unavailable_fields") or {}
            partial = bool(unavailable)
            if partial:
                warnings.append(
                    "Partial analysis: "
                    + ", ".join(sorted(unavailable))
                    + " could not be collected; restricted fields "
                    "are listed, never invented."
                )
            payload: Dict[str, Any] = dict(analysis)
            payload["profile"] = {
                "username": username,
                "unavailable_fields": dict(unavailable),
            }
            payload["metadata_completeness"] = completeness
            payload["partial"] = partial
            title = f"Public information @{username}"
            subtitle = (
                "Source: public profile (bio + external link). "
                "Links are categorized, never visited."
                + (" PARTIAL - some fields were restricted or "
                   "unavailable." if partial else "")
            )
            rows: List[Tuple[str, str]] = [
                ("Source", f"public profile @{username}"),
                ("Status",
                 "PARTIAL - restricted/unavailable fields listed"
                 if partial else "complete"),
                ("Bio words", str(analysis["word_count"])),
                ("Metadata completeness",
                 f"{completeness['percent_available']}% available "
                 f"({completeness['available']}/"
                 f"{completeness['total_fields']} fields; "
                 f"{completeness['empty']} empty, "
                 f"{completeness['restricted']} restricted, "
                 f"{completeness['unavailable']} unavailable)"),
            ]
            report_username = username
            report_target: Optional[str] = None
            report_folder: Optional[str] = None
            report_source = "public profile"
        else:
            ui.plain(
                "Paste the public text, then press Enter on an "
                "empty line. The report is labelled as pasted "
                "public text; no username is asked for.",
                "cyan",
            )
            lines: List[str] = []
            total_chars = 0
            truncated = False
            while True:
                line = ui.sanitize_terminal_text(self.input(""))
                if not line.strip():
                    break
                if len(lines) >= self._PASTED_LINE_LIMIT:
                    truncated = True
                    break
                remaining = self._PASTED_CHAR_LIMIT - total_chars
                if len(line) + 1 > remaining:
                    if remaining > 1:
                        # Drop the partial final token: a contact
                        # sliced in half at the limit must never
                        # be reported as a shorter, different one.
                        cut = line[:remaining - 1]
                        boundary = max(
                            cut.rfind(ch) for ch in " \t"
                        )
                        if boundary > 0:
                            cut = cut[:boundary]
                        if cut.strip():
                            lines.append(cut)
                            total_chars += len(cut) + 1
                    truncated = True
                    break
                lines.append(line)
                total_chars += len(line) + 1
            if not lines:
                ui.error(
                    "[IE-1003] No public text was pasted. Choose "
                    "[2] again and paste at least one line, or "
                    "blank at the choice prompt to cancel."
                )
                return
            text = "\n".join(lines)
            analysis = analyze_bio(text, source="pasted public text")
            if truncated:
                warnings.append(
                    "Pasted text was truncated at the analysis "
                    f"limit ({self._PASTED_LINE_LIMIT} lines / "
                    f"{self._PASTED_CHAR_LIMIT} characters); the "
                    "report covers the text that was analyzed."
                )
                ui.warn(
                    "Pasted text limit reached; analyzing the "
                    "text within the limit and labelling the "
                    "report as truncated."
                )
            payload = dict(analysis)
            payload["input"] = {
                "source": "pasted public text",
                "lines": len(lines),
                "characters": len(text),
                "truncated": truncated,
                "line_limit": self._PASTED_LINE_LIMIT,
                "character_limit": self._PASTED_CHAR_LIMIT,
            }
            payload["partial"] = truncated
            title = "Public information analysis"
            subtitle = (
                "Source: pasted public text. Links are "
                "categorized, never visited."
                + (" PARTIAL - pasted text was truncated at the "
                   "analysis limit." if truncated else "")
            )
            rows = [
                ("Source", "pasted public text"),
                ("Status",
                 "PARTIAL - truncated at the analysis limit"
                 if truncated else "complete"),
                ("Input lines", str(len(lines))),
                ("Input characters", str(len(text))),
                ("Text words", str(analysis["word_count"])),
            ]
            report_username = ""
            report_target = "pasted public text"
            report_folder = "pasted-text"
            report_source = "pasted public text"
        counts = analysis["counts"]
        capped = [
            name for name, hit in analysis["truncated"].items() if hit
        ]
        if capped or analysis["text_truncated"]:
            warnings.append(
                "Analysis lists are bounded; exact totals are in "
                "the report counts (bounded: "
                + ", ".join(sorted(capped) or ["text"])
                + ")."
            )
            payload["partial"] = True
        display_limit = 50

        def count_row(label: str, shown: int, total: int) -> None:
            note = (
                f" (showing {min(shown, display_limit)} of {total}; "
                "full list in the report)"
                if total > min(shown, display_limit) else ""
            )
            rows.append((label, f"{total}{note}"))

        count_row("Public emails", len(analysis["emails"]),
                  counts["emails"])
        for email in analysis["emails"][:display_limit]:
            rows.append((
                "Public email",
                f"{email['value']} [{email['confidence']} - "
                f"{email['reason']}]",
            ))
        count_row("Public phones", len(analysis["phones"]),
                  counts["phones"])
        for phone in analysis["phones"][:display_limit]:
            rows.append((
                "Public phone",
                f"{phone['value']} [{phone['confidence']} - "
                f"{phone['reason']}]",
            ))
        link_summary = analysis["link_intelligence"]
        count_row("Unique links", len(link_summary["links"]),
                  link_summary["unique"])
        for link in link_summary["links"][:display_limit]:
            rows.append((
                f"Link category: {link['category']}",
                f"{link['normalized']} "
                f"[{', '.join(link['sources'])}]",
            ))
        rows.append(("Duplicate links",
                     str(link_summary["duplicate_count"])))
        for duplicate in link_summary["duplicates"][:20]:
            rows.append((
                "Duplicate link",
                f"{duplicate['normalized']} "
                f"x{duplicate['occurrences']} "
                f"[{', '.join(duplicate['sources'])}]",
            ))
        rows.append(("Malformed links",
                     str(link_summary["malformed_count"])))
        for malformed in link_summary["malformed"][:20]:
            rows.append((
                "Malformed link",
                f"{malformed['original']} "
                f"[{malformed['source']} - {malformed['reason']}]",
            ))
        count_row("Hashtag count", len(analysis["hashtags"]),
                  counts["hashtags"])
        rows.append((
            "Hashtags",
            ", ".join(analysis["hashtags"][:display_limit]) or "none",
        ))
        count_row("Mention count", len(analysis["mentions"]),
                  counts["mentions"])
        rows.append((
            "Mentions",
            ", ".join(analysis["mentions"][:display_limit]) or "none",
        ))
        ui.show_key_values(title, rows, subtitle=subtitle)
        try:
            paths = generate_report(
                self.report_dir, report_username, "public-information",
                payload, formats=("txt", "json", "csv", "html"),
                source=report_source,
                warnings=warnings,
                target=report_target,
                folder_name=report_folder,
            )
        except (OSError, ValueError) as exc:
            self._show_error(
                exc, "public information analysis",
                "Could not save report: ",
            )
            return
        for path in paths:
            ui.success(f"Report saved: {path}")

    # -- module 13: configuration manager ---------------------------------
    def _settings_details(self, cfg: Config) -> Dict[str, str]:
        """Per-setting notes: resolved folders, env overrides."""
        details: Dict[str, str] = {
            "report_dir": f"folder: {cfg.resolved_report_path}",
            "session_dir": f"folder: {cfg.resolved_session_path}",
        }
        for key, env_name in env_override_names().items():
            note = f"{env_name} override in force"
            details[key] = (
                f"{details[key]}; {note}" if key in details else note
            )
        return details

    def _show_settings_view(self, cfg: Config) -> None:
        config_file = Path(self.config_path).expanduser()
        try:
            config_shown = config_file.resolve()
        except (OSError, RuntimeError):
            config_shown = config_file.absolute()
        status = config_status(self.config_path)
        rows = [
            ("Config file", str(config_shown)),
            ("File status", str(status["file_status"])),
            ("Schema version", str(status["schema_version"])),
            ("Report folder", str(cfg.resolved_report_path)),
            ("Session folder", str(cfg.resolved_session_path)),
            (
                "Relative folders",
                "resolved from the folder the tool "
                "was started in",
            ),
            ("Backups", str(status["backup_count"])),
        ]
        if status["latest_backup"]:
            rows.append(("Latest backup", str(status["latest_backup"])))
        if status["unknown_keys"]:
            rows.append((
                "Unknown keys kept",
                ", ".join(status["unknown_keys"]),
            ))
        ui.show_key_values("Settings - Locations", rows)
        for problem in status["problems"]:
            ui.warn(problem)
        ui.show_settings(cfg.to_dict(), self._settings_details(cfg))

    def _apply_config(self, new_config: Config) -> None:
        """Apply session + logging together, or not at all."""
        old_config = self.config
        old_session_dir = self.session.session_dir
        try:
            self.config = new_config
            self.session.session_dir = new_config.session_path
            setup_logging(new_config.log_level)
        except Exception:
            self.config = old_config
            self.session.session_dir = old_session_dir
            setup_logging(old_config.log_level)
            raise

    def _offer_directory_copy(
        self, key: str, old_config: Config, new_config: Config
    ) -> None:
        """Warn about a folder change; offer a copy, never a move."""
        if key == "session_dir":
            old_dir = old_config.resolved_session_path
            new_dir = new_config.resolved_session_path
        else:
            old_dir = old_config.resolved_report_path
            new_dir = new_config.resolved_report_path
        if old_dir == new_dir:
            return
        ui.warn(
            f"{key} changed: {old_dir} -> {new_dir}. "
            "Existing files stay in the old folder."
        )
        if key == "session_dir":
            prompt = (
                "[?] Copy saved session files to the new folder? "
                "They stay owner-only; contents are never shown. "
                "(y/N): "
            )
        else:
            prompt = (
                "[?] Copy existing reports/downloads to the new "
                "folder? Originals stay untouched. (y/N): "
            )
        answer = self.input(prompt).strip().lower()
        if answer not in ("y", "yes"):
            ui.plain(
                "Copy skipped. Old files remain in "
                f"{old_dir}.",
                "cyan",
            )
            return
        try:
            if key == "session_dir":
                summary = copy_session_files(old_dir, new_dir)
            else:
                summary = copy_directory_contents(old_dir, new_dir)
        except OSError as exc:
            self._show_error(
                exc, "configuration manager",
                "Copy failed; the new setting is saved and "
                "originals are untouched: ",
            )
            return
        ui.success(
            f"Copied {summary['copied']} file(s) "
            f"({summary['bytes_copied']} bytes) to {new_dir}; "
            f"skipped {summary['skipped_existing']} existing, "
            f"skipped {summary['skipped_symlink']} symlinked, "
            f"skipped {summary['skipped_other']} other; "
            f"{summary['failed']} failed."
        )
        if summary["truncated"]:
            ui.warn(
                "Copy reached its safety limit and stopped; "
                "remaining files stay in the old folder."
            )
        if summary["failed"]:
            ui.warn(
                "[IE-6005] Some files could not be copied; "
                "originals are untouched in the old folder."
            )

    def _confirm(self, prompt: str) -> bool:
        return self.input(prompt).strip().lower() in ("y", "yes")

    def _backup_configuration(self) -> None:
        try:
            target, excluded = backup_config(
                self.config_path, config=self.config
            )
        except (OSError, ValueError) as exc:
            self._show_error(
                exc, "configuration manager",
                "Could not back up configuration: ",
            )
            return
        ui.success(f"Configuration backup saved: {target}")
        if excluded:
            ui.warn(
                "Secret-looking keys were not copied into the "
                "backup: " + ", ".join(excluded)
            )

    def _restore_configuration(self) -> None:
        backups = list_config_backups(self.config_path)
        if not backups:
            ui.warn(
                "No configuration backup found next to "
                f"{self.config_path}. Choose [2] to create one."
            )
            return
        rows = [
            (str(index), backup.name)
            for index, backup in enumerate(backups, start=1)
        ]
        ui.show_key_values("Configuration backups", rows)
        raw = self.input(
            "[?] Backup number to restore (blank cancels): "
        ).strip()
        if not raw:
            ui.plain("Restore cancelled; settings unchanged.", "cyan")
            return
        digits = "".join(
            str(int(ch)) if ch.isdecimal() else ch for ch in raw
        )
        if not digits.isdigit() or not 1 <= int(digits) <= len(backups):
            ui.error("[IE-1003] Unknown backup number.")
            return
        chosen = backups[int(digits) - 1]
        state, problems = validate_backup(chosen)
        if problems:
            ui.error(
                "[IE-1003] Backup did not validate: "
                + "; ".join(problems)
            )
            return
        restored = state.stored_config
        changes = [
            f"{key}: {self.config.to_dict()[key]} -> "
            f"{restored.to_dict()[key]}"
            for key in restored.to_dict()
            if self.config.to_dict()[key] != restored.to_dict()[key]
        ]
        ui.plain(
            "Restore would change: "
            + ("; ".join(changes) if changes else "nothing"),
            "cyan",
        )
        if not self._confirm(
            "[?] Restore this backup? The current config file is "
            "preserved first. (y/N): "
        ):
            ui.plain("Restore cancelled; settings unchanged.", "cyan")
            return
        old_config = self.config
        try:
            _, preserved = restore_config(chosen, self.config_path)
        except (OSError, ValueError) as exc:
            self._show_error(
                exc, "configuration manager",
                "Could not restore configuration: ",
            )
            return
        effective = load_config(self.config_path)
        self._apply_config(effective)
        ui.success(f"Configuration restored from {chosen}.")
        if preserved is not None:
            ui.plain(
                f"Previous config preserved as {preserved}.", "cyan"
            )
        overrides = env_override_names()
        if overrides:
            ui.warn(
                "Environment overrides still in force: "
                + ", ".join(sorted(overrides.values()))
            )
        for key in DIRECTORY_SETTINGS:
            self._offer_directory_copy(key, old_config, effective)
        self._show_settings_view(effective)

    def _reset_configuration(self) -> None:
        defaults = Config()
        state = read_config_file(self.config_path)
        stored = state.stored_config
        changes = [
            f"{key}: {stored.to_dict()[key]} -> "
            f"{defaults.to_dict()[key]}"
            for key in defaults.to_dict()
            if stored.to_dict()[key] != defaults.to_dict()[key]
        ]
        ui.plain(
            "Reset would change: "
            + ("; ".join(changes) if changes else "nothing"),
            "cyan",
        )
        if not self._confirm(
            "[?] Reset all settings to defaults? A recovery "
            "backup is saved first. Reports, downloads and the "
            "saved session are not deleted. (y/N): "
        ):
            ui.plain("Reset cancelled; settings unchanged.", "cyan")
            return
        old_config = self.config
        try:
            preserved = None
            if state.status == "ok":
                preserved, _ = backup_config(self.config_path)
            elif state.status != "missing":
                preserved = preserve_config_file(
                    self.config_path, "pre-reset"
                )
            save_config(defaults, self.config_path)
        except (OSError, ValueError) as exc:
            self._show_error(
                exc, "configuration manager",
                "Could not save configuration: ",
            )
            return
        # Reload so environment overrides still win and are shown.
        effective = load_config(self.config_path)
        self._apply_config(effective)
        ui.success(
            f"Settings reset to defaults in {self.config_path}."
        )
        if preserved is not None:
            ui.plain(
                f"Recovery backup saved as {preserved}.", "cyan"
            )
        overrides = env_override_names()
        if overrides:
            ui.warn(
                "Environment overrides still in force: "
                + ", ".join(sorted(overrides.values()))
            )
        for key in DIRECTORY_SETTINGS:
            self._offer_directory_copy(key, old_config, effective)
        self._show_settings_view(effective)

    def _change_setting(self) -> None:
        state = read_config_file(self.config_path)
        if state.status == "symlink":
            ui.error(
                "[IE-6006] Config file is a symbolic link and is "
                "not followed; replace it with a regular file."
            )
            return
        if state.status not in ("ok", "missing"):
            ui.warn(
                f"Config file is {state.status}; saving will copy "
                "it aside first, then write valid settings."
            )
        # Edit the stored file values, never the env-merged view:
        # an environment override must not be baked into the file,
        # and changes made to other settings since startup are
        # preserved instead of overwritten from a stale copy.
        stored = state.stored_config
        keys = list(stored.to_dict().keys())
        ui.plain("Settings: " + ", ".join(keys), "cyan")
        key = self.input("[?] Setting name: ").strip().lower()
        if key not in keys:
            ui.error("[IE-1003] Unknown setting.")
            return
        value = self.input(f"[?] New value for {key}: ").strip()
        data = stored.to_dict()
        if isinstance(data[key], bool):
            lowered = value.lower()
            if lowered in ("true", "yes", "on", "1"):
                data[key] = True
            elif lowered in ("false", "no", "off", "0"):
                data[key] = False
            else:
                ui.error(
                    "[IE-1003] This setting needs true or false."
                )
                return
        elif isinstance(data[key], int):
            digits = "".join(
                str(int(ch)) if ch.isdecimal() else ch
                for ch in value
            )
            if not re.fullmatch(r"-?\d+", digits):
                ui.error("[IE-1003] This setting needs a number.")
                return
            data[key] = int(digits)
        else:
            if not value:
                ui.error("[IE-1003] This setting needs a value.")
                return
            data[key] = value
        # Validate exactly as entered so out-of-range or malformed
        # values are reported, never silently changed.
        problems = Config(**data).validate()
        if problems:
            ui.error("[IE-1003] " + "; ".join(problems))
            return
        new_stored = Config(**data).normalized()
        if not self._confirm(
            f"[?] Save {key} = {new_stored.to_dict()[key]}? "
            "(y/N): "
        ):
            ui.plain("Change cancelled; settings unchanged.", "cyan")
            return
        old_config = self.config
        try:
            save_config(
                new_stored,
                self.config_path,
                expected_digest=state.digest,
            )
        except (OSError, ValueError) as exc:
            self._show_error(exc, "configuration manager",
                             "Could not save configuration: ")
            return
        effective = load_config(self.config_path)
        self._apply_config(effective)
        env_key = "INSTA_EYE_" + key.upper()
        if env_key in os.environ and os.environ[env_key].strip():
            ui.warn(
                f"{env_key} is set in the environment and "
                "overrides this saved value while it is set."
            )
        ui.success(
            f"Saved {key} = {new_stored.to_dict()[key]} "
            f"to {self.config_path}"
        )
        if key in DIRECTORY_SETTINGS:
            self._offer_directory_copy(key, old_config, effective)

    def configuration_manager(self) -> None:
        cfg = self.config
        self._show_settings_view(cfg)
        choice = ui.ask_choice(
            ["1", "2", "3", "4", "5"], self.input,
            "[1] Change a setting  [2] Backup  [3] Restore  "
            "[4] Reset to defaults  [5] Back",
        )
        if choice == "1":
            self._change_setting()
        elif choice == "2":
            self._backup_configuration()
        elif choice == "3":
            self._restore_configuration()
        elif choice == "4":
            self._reset_configuration()


    # -- module 14: about & developer -----------------------------------
    def _open_about_link(self) -> None:
        """List every verified link; open the chosen one safely."""
        rows = [
            (f"[{index}] {link.label}", link.url)
            for index, link in enumerate(PROFILE_LINKS, start=1)
        ]
        ui.show_key_values(
            "Open a link",
            rows,
            "Select a number to open it in your browser, or "
            "long-press / select the URL text to copy it.",
        )
        options = [str(n) for n in range(1, len(PROFILE_LINKS) + 1)]
        choice = ui.ask_choice(
            options + ["0"], self.input,
            "Open link number (0 = back)",
        )
        if choice is None or choice == "0":
            return
        link = PROFILE_LINKS[int(choice) - 1]
        if open_profile_link(link):
            ui.success(f"Opening {link.label}: {link.url}")
        else:
            ui.warn(
                "Could not open a browser here. Copy this URL "
                f"manually: {link.url}"
            )

    def about_developer(self) -> None:
        """Premium About screen; modules 1-13 are untouched."""
        sections = dict(about_sections())
        groups = section_groups()
        while True:
            ui.show_about_section(
                "About & Developer",
                [
                    DEVELOPER_NAME,
                    DEVELOPER_TITLE,
                    SLOGAN,
                    f"INSTA EYE v{__version__}",
                ],
            )
            labels = [label for label, _titles in groups]
            labels.append("Open a link")
            for index, label in enumerate(labels, start=1):
                ui.plain(f"  [{index}] {label}", "cyan")
            ui.plain("  [0] Back to main menu", "grey70")
            options = [str(n) for n in range(0, len(labels) + 1)]
            choice = ui.ask_choice(
                options, self.input, "About section (0 = back)"
            )
            if choice is None or choice == "0":
                return
            index = int(choice) - 1
            if index == len(groups):
                self._open_about_link()
                continue
            _label, titles = groups[index]
            for title in titles:
                ui.show_about_section(title, sections[title])

    # -- dispatch / main loop ----------------------------------------------
    @property
    def modules(self) -> Dict[str, Callable[[], None]]:
        return {
            "1": self.profile_info,
            "2": self.download_profile_pic,
            "3": self.download_posts,
            "4": self.download_stories,
            "5": self.email_phone_extractor,
            "6": self.followers_following,
            "7": self.login_instagram,
            "8": self.profile_intelligence,
            "9": self.follow_intelligence,
            "10": self.report_history,
            "11": self.username_intelligence,
            "12": self.public_info_analysis,
            "13": self.configuration_manager,
            "14": self.about_developer,
        }

    def dispatch(self, choice: str) -> bool:
        """Run one menu choice. Returns False when the tool should exit."""
        choice = choice.strip().lower()
        if len(choice) <= 2 and choice.isdecimal():
            choice = str(int(choice))
        if choice in ("99", "exit", "quit", "q"):
            ui.console.print(
                "\n[bold cyan]Thank you for using INSTA EYE.[/bold cyan]"
            )
            ui.console.print(
                "[bold white]Stay safe. Stay ethical.[/bold white]"
            )
            ui.console.print(f"[bold red]{ui.SLOGAN}[/bold red]\n")
            return False
        if choice == "about":
            choice = "14"
        handler = self.modules.get(choice)
        if handler is None:
            ui.error("[IE-1003] Invalid choice. Enter 1-14 or 99.")
            return True
        try:
            handler()
        except EOFError:
            ui.warn("Input closed. Exiting cleanly...")
            return False
        except KeyboardInterrupt:
            ui.warn("Module interrupted.")
        except Exception as exc:  # noqa: BLE001 - keep the tool alive
            info = classify_error(exc, f"menu {choice}")
            logger.exception(
                "module failed (%s/%s)", info.category, info.code
            )
            ui.error(f"[{info.code}] {info.message}")
            if info.suggestion and info.suggestion not in info.message:
                ui.plain(f"  Next: {info.suggestion}", "grey70")
        return True

    def run(self) -> int:
        """Main menu loop."""
        ui.refresh_prompt()
        ui.show_banner(
            self.session.logged_in_as,
            session_detail=self.session.status_line(),
        )
        while True:
            ui.show_menu()
            try:
                choice = self.input(ui.PROMPT)
            except EOFError:
                self.dispatch("99")
                return 0
            except KeyboardInterrupt:
                ui.warn("Interrupted by user. Exiting cleanly...")
                return 0
            if not choice.strip():
                continue
            if not self.dispatch(choice):
                return 0
            try:
                self.input("\nPress Enter to return to the menu...")
            except (EOFError, KeyboardInterrupt):
                return 0
            ui.show_banner(
                self.session.logged_in_as,
                session_detail=self.session.status_line(),
            )


def main(argv: Optional[List[str]] = None) -> int:
    """Entry point used by main.py.

    No arguments starts the interactive dashboard. ``--help`` and
    ``--version`` print and exit without touching the network.
    """
    parser = argparse.ArgumentParser(
        prog="insta-eye",
        description="DARK IBRAHIM INSTA EYE - Instagram OSINT & Scraper Suite. "
        "Run without arguments for the interactive menu.",
    )
    parser.add_argument(
        "--version", action="version",
        version=f"DARK IBRAHIM INSTA EYE v{__version__}",
    )
    parser.add_argument(
        "--diagnostics", action="store_true",
        help="show Python/dependency diagnostics for this interpreter and exit",
    )
    args = parser.parse_args(argv)
    if args.diagnostics:
        print(format_diagnostics())
        return 0
    app = InstaEyeApp()
    return app.run()


if __name__ == "__main__":
    sys.exit(main())
