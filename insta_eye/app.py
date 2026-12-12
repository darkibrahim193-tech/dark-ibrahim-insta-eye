"""INSTA EYE application: menu dispatch and module handlers.

Modules 1-7 preserve the v4.0.4 workflow; 8-13 add profile/follow
intelligence, reporting, username intelligence, public information
analysis and the configuration manager. Every menu option is wired
to a real implementation.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from . import ui
from .compare import (
    compare_follow_lists,
    duplicate_report,
    export_usernames,
    read_username_file,
)
from .config import Config, default_config_path, load_config, save_config
from .errors import map_error, setup_logging
from .extract import analyze_bio, extract_contacts
from .profile import (
    analyze_profile,
    compare_profiles,
    download_image,
    fmt_num,
    profile_to_dict,
)
from .reports import generate_report, list_reports, search_reports
from .session import SessionManager, instaloader_available
from .snapshots import latest_diff, list_snapshots, load_snapshot, save_snapshot
from .storage import dedupe_preserving_order, write_lines
from .username_intel import compare_usernames, similar_from_file
from .validation import confined_path, parse_int, user_output_dir, validate_username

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
        if not instaloader_available():
            ui.error(
                "instaloader is not installed. Run: pip install -r requirements.txt"
            )
            return False
        return True

    def get_profile(self, username: str) -> Optional[Any]:
        """Fetch a profile, mapping errors to clear messages."""
        if not self._loader_ready():
            return None
        import instaloader

        try:
            return instaloader.Profile.from_username(
                self.session.loader.context, username
            )
        except Exception as exc:  # noqa: BLE001 - mapped for the user
            category, message = map_error(exc)
            logger.warning("profile fetch failed (%s)", category)
            ui.error(message)
            return None

    def ensure_login(self) -> bool:
        if self.session.is_logged_in:
            return True
        ui.warn("This module needs an Instagram login.")
        answer = self.input("[?] Log in now? (y/n): ").strip().lower()
        if answer != "y":
            return False
        ok, message = self.session.interactive_login(input_fn=self.input)
        (ui.success if ok else ui.error)(message)
        return ok

    def _fetch_usernames(self, profile: Any, kind: str, cap: int) -> List[str]:
        """Fetch followers/following with cap, dedupe and progress."""
        iterator = (
            profile.get_followers() if kind == "followers" else profile.get_followees()
        )
        names: List[str] = []
        seen = set()
        for person in iterator:
            name = str(getattr(person, "username", "")).lower()
            if not name or name in seen:
                continue
            seen.add(name)
            names.append(name)
            if len(names) % 50 == 0:
                ui.plain(f"  ... {len(names)} {kind} so far", "cyan")
            if len(names) >= cap:
                ui.warn(f"Reached the configured cap of {cap} {kind}.")
                break
        return names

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
            ("Username", f"@{data['username']}"),
            ("Full Name", data["full_name"] or "N/A"),
            ("User ID", str(data["userid"])),
            ("Bio", data["biography"] or "N/A"),
            ("External URL", data["external_url"] or "N/A"),
            ("Followers", fmt_num(data["followers"])),
            ("Following", fmt_num(data["following"])),
            ("Posts", fmt_num(data["posts"])),
            ("Private", "Yes" if data["is_private"] else "No"),
            ("Verified", "Yes" if data["is_verified"] else "No"),
            ("Business", "Yes" if data["is_business_account"] else "No"),
            ("Profile Pic URL", data["profile_pic_url"] or "N/A"),
        ]
        ui.show_key_values(f"Profile @{data['username']}", rows)
        folder = user_output_dir(self.report_dir, username)
        info_path = confined_path(folder, f"{username.lower()}_info.txt")
        lines = [f"{key:<16}: {value}" for key, value in rows]
        write_lines(info_path, ["DARK IBRAHIM INSTA EYE - Profile Info", ""] + lines)
        ui.success(f"Saved to {info_path}")
        save_snapshot(self.report_dir, data, self.config.snapshot_retention)
        ui.success("Profile snapshot saved for change tracking.")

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
        if not url:
            ui.error("No profile picture URL available for this account.")
            return
        folder = user_output_dir(self.report_dir, username)
        out_path = confined_path(folder, "profile_pic.jpg")
        ui.info("Downloading profile picture ...")
        try:
            meta = download_image(url, out_path)
        except Exception as exc:  # noqa: BLE001
            category, message = map_error(exc)
            logger.warning("profile pic download failed (%s)", category)
            ui.error(message)
            return
        ui.success(
            f"Saved to {out_path} ({meta['size_kb']} KB, "
            f"{meta['format']} {meta['width']}x{meta['height']})"
        )

    # -- module 3: posts / reels ---------------------------------------
    def download_posts(self) -> None:
        username = ui.ask_username(self.input)
        if not username:
            return
        raw = self.input(
            f"[?] How many latest posts? (default {self.config.posts_limit}, max 50): "
        )
        limit = parse_int(raw, self.config.posts_limit, 1, 50)
        ui.info(f"Fetching @{username} ...")
        profile = self.get_profile(username)
        if profile is None:
            return
        data = profile_to_dict(profile)
        if data["is_private"] and not self.session.is_logged_in:
            ui.error("Private account - log in with an account that follows it.")
            return
        folder = user_output_dir(self.report_dir, username)
        target = confined_path(folder, "posts")
        target.mkdir(parents=True, exist_ok=True)
        ui.info(f"Downloading latest {limit} post(s) ...")
        count = 0
        try:
            for post in profile.get_posts():
                if count >= limit:
                    break
                try:
                    self.session.loader.download_post(post, target=str(target))
                    count += 1
                    kind = "Reel/Video" if getattr(post, "is_video", False) else "Photo"
                    ui.success(f"{count}. {kind} - {getattr(post, 'date_utc', '')}")
                except Exception as exc:  # noqa: BLE001 - keep the rest
                    _, message = map_error(exc)
                    ui.warn(f"Skipped one post: {message}")
        except Exception as exc:  # noqa: BLE001
            _, message = map_error(exc)
            ui.error(message)
        ui.success(f"Done: {count} post(s) saved in {target}/")

    # -- module 4: stories ----------------------------------------------
    def download_stories(self) -> None:
        username = ui.ask_username(self.input)
        if not username:
            return
        ui.info(f"Fetching @{username} ...")
        profile = self.get_profile(username)
        if profile is None:
            return
        if not self.session.is_logged_in:
            ui.warn("Stories need a login with an account that can view them.")
            if not self.ensure_login():
                ui.error("Cannot fetch stories without login.")
                return
        data = profile_to_dict(profile)
        folder = user_output_dir(self.report_dir, username)
        target = confined_path(folder, "stories")
        target.mkdir(parents=True, exist_ok=True)
        ui.info(f"Fetching stories of @{username} ...")
        count = 0
        try:
            for story in self.session.loader.get_stories(userids=[data["userid"]]):
                for item in story.get_items():
                    try:
                        self.session.loader.download_storyitem(
                            item, target=str(target)
                        )
                        count += 1
                    except Exception as exc:  # noqa: BLE001
                        _, message = map_error(exc)
                        ui.warn(f"Skipped one story item: {message}")
        except Exception as exc:  # noqa: BLE001
            _, message = map_error(exc)
            ui.error(message)
            return
        if count:
            ui.success(f"Done: {count} story item(s) saved in {target}/")
        else:
            ui.warn("No active stories found for this user.")

    # -- module 5: email / phone extractor ------------------------------
    def email_phone_extractor(self) -> None:
        username = ui.ask_username(self.input)
        if not username:
            return
        ui.info(f"Fetching @{username} ...")
        profile = self.get_profile(username)
        if profile is None:
            return
        data = profile_to_dict(profile)
        contacts = extract_contacts(data["biography"], source="bio")
        checked = 0
        if self.config.captions_scan_limit:
            ui.info("Reading latest captions ...")
            try:
                for post in profile.get_posts():
                    if checked >= self.config.captions_scan_limit:
                        break
                    contacts.extend(
                        extract_contacts(
                            getattr(post, "caption", "") or "", source="caption"
                        )
                    )
                    checked += 1
            except Exception as exc:  # noqa: BLE001 - bio results still valid
                _, message = map_error(exc)
                ui.warn(f"Could not read all captions: {message}")
        unique = {}
        for contact in contacts:
            key = (contact.kind, contact.value)
            if key not in unique or contact.confidence == "high":
                unique[key] = contact
        contacts = sorted(unique.values(), key=lambda c: (c.kind, c.value))
        ui.plain(f"Captions scanned: {checked}", "cyan")
        if contacts:
            ui.show_key_values(
                "Publicly listed contacts",
                [
                    (c.kind, f"{c.value}  [{c.confidence} - {c.reason}]")
                    for c in contacts
                ],
            )
        else:
            ui.warn("No publicly listed email or phone found.")
        folder = user_output_dir(self.report_dir, username)
        out_path = confined_path(folder, "emails_phones.txt")
        lines = [f"DARK IBRAHIM INSTA EYE - Contacts for @{username}", ""]
        for contact in contacts:
            lines.append(
                f"{contact.kind}: {contact.value} "
                f"[{contact.confidence}] {contact.reason}"
            )
        if not contacts:
            lines.append("None found")
        write_lines(out_path, lines)
        ui.success(f"Saved to {out_path}")

    # -- module 6: followers / following --------------------------------
    def followers_following(self) -> None:
        username = ui.ask_username(self.input)
        if not username:
            return
        if not self.session.is_logged_in:
            ui.warn("Follower lists need an Instagram login.")
            if not self.ensure_login():
                ui.error("Cannot fetch lists without login.")
                return
        ui.info(f"Fetching @{username} ...")
        profile = self.get_profile(username)
        if profile is None:
            return
        which = ui.ask_choice(
            ["1", "2", "3"], self.input, "[1] Followers  [2] Following  [3] Both"
        )
        if which is None:
            return
        raw_cap = self.input(
            f"[?] Max entries per list (default {self.config.follower_cap}): "
        )
        cap = parse_int(raw_cap, self.config.follower_cap, 1, 100000)
        folder = user_output_dir(self.report_dir, username)
        for kind, wanted in (("followers", which in ("1", "3")),
                             ("following", which in ("2", "3"))):
            if not wanted:
                continue
            ui.info(f"Fetching {kind} (cap {cap}) ...")
            try:
                names = self._fetch_usernames(profile, kind, cap)
            except Exception as exc:  # noqa: BLE001 - keep previous file
                _, message = map_error(exc)
                ui.error(f"{kind} fetch stopped: {message} Previous file kept.")
                continue
            for fmt in ("txt", "json", "csv"):
                export_usernames(confined_path(folder, f"{kind}.{fmt}"), names, fmt)
            ui.success(
                f"{len(names)} {kind} saved to {folder}/{kind}.txt (+json/csv)"
            )

    # -- module 7: login --------------------------------------------------
    def login_instagram(self) -> None:
        if not self._loader_ready():
            return
        if self.session.is_logged_in:
            ui.success(f"Currently logged in as @{self.session.logged_in_as}")
            answer = self.input("[?] Log out? (y/n): ").strip().lower()
            if answer == "y":
                _, message = self.session.logout()
                ui.warn(message)
            return
        ui.warn("Not logged in.")
        ok, message = self.session.interactive_login(input_fn=self.input)
        (ui.success if ok else ui.error)(message)

    # -- module 8: advanced profile intelligence --------------------------
    def profile_intelligence(self) -> None:
        choice = ui.ask_choice(
            ["1", "2", "3"], self.input,
            "[1] Analyze profile  [2] Compare two profiles  "
            "[3] Snapshot changes",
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
            save_snapshot(self.report_dir, data, self.config.snapshot_retention)
            bio = analysis["bio_analysis"]
            ui.show_key_values(
                f"Profile intelligence @{data['username']}",
                [
                    ("Account type", str(analysis["account_type"])),
                    ("Followers", fmt_num(data["followers"])),
                    ("Following", fmt_num(data["following"])),
                    ("Posts", fmt_num(data["posts"])),
                    ("Follower/following ratio",
                     str(analysis["follower_following_ratio"])),
                    ("Bio words", str(bio["word_count"])),
                    ("Public emails", str(len(bio["emails"]))),
                    ("Public phones", str(len(bio["phones"]))),
                    ("Public links", str(len(bio["links"]))),
                    ("Hashtags", ", ".join(bio["hashtags"]) or "none"),
                    ("Mentions", ", ".join(bio["mentions"]) or "none"),
                ],
            )
            paths = generate_report(
                self.report_dir, username, "profile-intelligence",
                analysis, formats=("txt", "json", "html"),
            )
            for path in paths:
                ui.success(f"Report saved: {path}")
        elif choice == "2":
            first = ui.ask_username(self.input, "First username")
            second = ui.ask_username(self.input, "Second username")
            if not first or not second:
                return
            profile_a = self.get_profile(first)
            profile_b = self.get_profile(second) if profile_a else None
            if profile_a is None or profile_b is None:
                return
            result = compare_profiles(profile_a, profile_b)
            rows = [
                (field, f"{values['first']}  vs  {values['second']}")
                for field, values in result["comparison"].items()
            ]
            ui.show_key_values(f"@{first} vs @{second}", rows)
            paths = generate_report(
                self.report_dir, first, f"compare-vs-{second}",
                result, formats=("txt", "json", "csv", "html"),
            )
            for path in paths:
                ui.success(f"Report saved: {path}")
        else:
            username = ui.ask_username(self.input)
            if not username:
                return
            snapshots = list_snapshots(self.report_dir, username)
            ui.plain(f"Snapshots stored: {len(snapshots)}", "cyan")
            diff = latest_diff(self.report_dir, username)
            if diff is None:
                ui.warn("Save at least two snapshots (module 1 or 8) to see changes.")
                return
            if not diff["changes"]:
                ui.success(f"No changes between {diff['from']} and {diff['to']}.")
                return
            rows = []
            for field, change in diff["changes"].items():
                delta = f" ({change['delta']:+})" if "delta" in change else ""
                rows.append((field, f"{change['before']} -> {change['after']}{delta}"))
            ui.show_key_values(
                f"Changes {diff['from']} -> {diff['to']}", rows
            )

    # -- module 9: followers/following intelligence -----------------------
    def follow_intelligence(self) -> None:
        ui.plain("Compare followers/following from files you provide "
                 "(TXT one per line, CSV or JSON).", "cyan")
        followers_path = self.input("[?] Followers file path: ").strip()
        following_path = self.input("[?] Following file path: ").strip()
        if not followers_path or not following_path:
            ui.error("Both file paths are needed.")
            return
        try:
            followers = read_username_file(Path(followers_path))
            following = read_username_file(Path(following_path))
        except (OSError, ValueError) as exc:
            ui.error(f"Could not read list files: {exc}")
            return
        result = compare_follow_lists(followers, following)
        duplicates = {
            "followers": duplicate_report(followers),
            "following": duplicate_report(following),
        }
        ui.show_key_values(
            "Followers / Following intelligence",
            [
                ("Followers", str(result["followers_count"])),
                ("Following", str(result["following_count"])),
                ("Mutual", str(result["mutual_count"])),
                ("Non-followers (don't follow back)",
                 str(result["non_followers_count"])),
                ("Fans (you don't follow back)", str(result["fans_count"])),
                ("Duplicate entries (followers)",
                 str(duplicates["followers"]["duplicate_entries"])),
                ("Duplicate entries (following)",
                 str(duplicates["following"]["duplicate_entries"])),
            ],
        )
        username = ui.ask_username(self.input, "Save reports under username")
        if not username:
            return
        folder = user_output_dir(self.report_dir, username)
        for name in ("mutual", "non_followers", "fans"):
            for fmt in ("txt", "json", "csv"):
                export_usernames(
                    confined_path(folder, f"{name}.{fmt}"),
                    result[name], fmt,  # type: ignore[arg-type]
                )
        paths = generate_report(
            self.report_dir, username, "follow-intelligence",
            {"comparison": result, "duplicates": duplicates},
            formats=("txt", "json", "csv", "html"),
        )
        for path in paths:
            ui.success(f"Report saved: {path}")

    # -- module 10: report history ----------------------------------------
    def report_history(self) -> None:
        choice = ui.ask_choice(
            ["1", "2"], self.input, "[1] List reports  [2] Search reports"
        )
        if choice is None:
            return
        if choice == "1":
            reports = list_reports(self.report_dir)
        else:
            keyword = self.input("[?] Search keyword: ").strip()
            reports = search_reports(self.report_dir, keyword)
        if not reports:
            ui.warn("No reports found.")
            return
        ui.show_key_values(
            f"Reports ({len(reports)})",
            [(str(index + 1), str(path)) for index, path in enumerate(reports[:50])],
        )

    # -- module 11: username intelligence ---------------------------------
    def username_intelligence(self) -> None:
        choice = ui.ask_choice(
            ["1", "2", "3"], self.input,
            "[1] Validate username  [2] Similar usernames from dataset  "
            "[3] Compare two usernames",
        )
        if choice is None:
            return
        if choice == "1":
            raw = self.input("[?] Username to validate: ")
            valid, name, reasons = validate_username(raw)
            if valid:
                ui.success(f"@{name} is a valid Instagram username format.")
            else:
                ui.error("Invalid: " + "; ".join(reasons))
        elif choice == "2":
            target = ui.ask_username(self.input, "Target username")
            dataset = self.input("[?] Dataset file path (TXT/CSV/JSON): ").strip()
            if not target or not dataset:
                return
            try:
                matches = similar_from_file(target, Path(dataset), limit=20)
            except (OSError, ValueError) as exc:
                ui.error(f"Could not read dataset: {exc}")
                return
            if not matches:
                ui.warn("No similar usernames found in the dataset.")
                return
            ui.show_key_values(
                f"Similar to @{target}",
                [
                    (str(m["username"]),
                     f"similarity {m['similarity']} "
                     f"(edit distance {m['edit_distance']})")
                    for m in matches
                ],
            )
        else:
            first = self.input("[?] First username: ")
            second = self.input("[?] Second username: ")
            result = compare_usernames(first, second)
            ui.show_key_values(
                "Username comparison",
                [(key, str(value)) for key, value in result.items()],
            )

    # -- module 12: public information analysis ---------------------------
    def public_info_analysis(self) -> None:
        choice = ui.ask_choice(
            ["1", "2"], self.input,
            "[1] Analyze a public profile  [2] Analyze pasted public text",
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
            data = profile_to_dict(profile)
            analysis = analyze_bio(data["biography"], data["external_url"])
            title = f"Public information @{username}"
        else:
            ui.plain("Paste the public text, then press Enter on an empty line.",
                     "cyan")
            lines = []
            while True:
                line = self.input("")
                if not line.strip():
                    break
                lines.append(line)
            analysis = analyze_bio("\n".join(lines))
            username = ui.ask_username(self.input, "Save report under username")
            if not username:
                return
            title = "Public information analysis"
        rows = [("Bio words", str(analysis["word_count"]))]
        for email in analysis["emails"]:  # type: ignore[union-attr]
            rows.append(("Email", f"{email['value']} [{email['confidence']}]"))
        for phone in analysis["phones"]:  # type: ignore[union-attr]
            rows.append(("Phone", f"{phone['value']} [{phone['confidence']}]"))
        for link in analysis["links"]:  # type: ignore[union-attr]
            rows.append(("Link", f"{link['url']} ({link['domain']})"))
        rows.append(("Hashtags", ", ".join(analysis["hashtags"]) or "none"))  # type: ignore[arg-type]
        rows.append(("Mentions", ", ".join(analysis["mentions"]) or "none"))  # type: ignore[arg-type]
        ui.show_key_values(title, rows)
        paths = generate_report(
            self.report_dir, username, "public-information",
            analysis, formats=("txt", "json", "csv", "html"),
        )
        for path in paths:
            ui.success(f"Report saved: {path}")

    # -- module 13: configuration manager ---------------------------------
    def configuration_manager(self) -> None:
        cfg = self.config
        ui.show_key_values(
            "Current configuration",
            [(key, str(value)) for key, value in cfg.to_dict().items()],
        )
        choice = ui.ask_choice(
            ["1", "2"], self.input, "[1] Change a setting  [2] Back"
        )
        if choice != "1":
            return
        keys = list(cfg.to_dict().keys())
        ui.plain("Settings: " + ", ".join(keys), "cyan")
        key = self.input("[?] Setting name: ").strip()
        if key not in keys:
            ui.error("Unknown setting.")
            return
        value = self.input(f"[?] New value for {key}: ").strip()
        data = cfg.to_dict()
        if isinstance(data[key], int):
            try:
                data[key] = int(value)
            except ValueError:
                ui.error("This setting needs a number.")
                return
        else:
            data[key] = value
        new_config = Config(**data).normalized()
        problems = new_config.validate()
        if problems:
            ui.error("; ".join(problems))
            return
        save_config(new_config, self.config_path)
        self.config = new_config
        self.session.session_dir = new_config.session_path
        setup_logging(new_config.log_level)
        ui.success(f"Saved {key} = {data[key]} to {self.config_path}")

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
        }

    def dispatch(self, choice: str) -> bool:
        """Run one menu choice. Returns False when the tool should exit."""
        choice = choice.strip().lower()
        if choice in ("99", "exit", "quit", "q"):
            ui.console.print(
                "\n[bold cyan]Thank you for using DARK IBRAHIM INSTA EYE.[/bold cyan]"
            )
            ui.console.print(
                "[bold white]Stay safe. Stay ethical. — DARK IBRAHIM[/bold white]\n"
            )
            return False
        handler = self.modules.get(choice)
        if handler is None:
            ui.error("Invalid choice. Enter 1-13 or 99.")
            return True
        try:
            handler()
        except KeyboardInterrupt:
            ui.warn("Module interrupted.")
        except Exception as exc:  # noqa: BLE001 - keep the tool alive
            category, message = map_error(exc)
            logger.exception("module failed (%s)", category)
            ui.error(message)
        return True

    def run(self) -> int:
        """Main menu loop."""
        ui.show_banner(self.session.logged_in_as)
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
            ui.show_banner(self.session.logged_in_as)


def main(argv: Optional[List[str]] = None) -> int:
    """Entry point used by main.py."""
    app = InstaEyeApp()
    return app.run()


if __name__ == "__main__":
    sys.exit(main())
