# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Phase 4 downloader engine tests (mocked network, no live requests)."""

import errno
import hashlib
import struct
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest.mock import MagicMock, patch

from insta_eye.errors import classify_error
from insta_eye.profile import download_image
from insta_eye.storage import (
    directory_snapshot,
    safe_filename,
    sha256_file,
    unique_path,
    verify_new_files,
)


def synthetic_png(width=320, height=240):
    def chunk(tag, data):
        raw = tag + data
        return (
            struct.pack(">I", len(data)) + raw
            + struct.pack(">I", zlib.crc32(raw) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
        + chunk(b"IEND", b"")
    )


def session_with(chunks, headers=None):
    response = MagicMock()
    response.headers = headers or {"Content-Type": "image/png"}
    response.iter_content.return_value = chunks
    response.raise_for_status.return_value = None
    session = MagicMock()
    session.get.return_value = response
    return session


class SafeFilenameTests(unittest.TestCase):
    def test_traversal_and_absolute_paths_stripped(self):
        self.assertEqual(safe_filename("../../etc/passwd"), "passwd")
        self.assertEqual(safe_filename("/etc/shadow"), "shadow")
        self.assertEqual(safe_filename("..\\..\\win.ini"), "win.ini")

    def test_control_reserved_and_hostile_chars(self):
        self.assertEqual(safe_filename("a\x00b\x1fc.jpg"), "a_b_c.jpg")
        self.assertEqual(safe_filename("CON.jpg"), "CON_.jpg")
        self.assertEqual(safe_filename('a<b>c:d"e|f?g*.png'),
                         "a_b_c_d_e_f_g_.png")
        self.assertEqual(safe_filename("..."), "download")
        self.assertEqual(safe_filename(""), "download")

    def test_unicode_preserved_and_overlong_truncated(self):
        self.assertEqual(safe_filename("ছবি.jpg"), "ছবি.jpg")
        name = safe_filename("x" * 300 + ".jpg")
        self.assertLessEqual(len(name.encode("utf-8")), 180)
        self.assertTrue(name.endswith(".jpg"))


class UniquePathTests(unittest.TestCase):
    def test_collision_gets_numbered_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "pic.jpg"
            target.write_bytes(b"old")
            self.assertEqual(unique_path(target).name, "pic_1.jpg")
            (Path(tmp) / "pic_1.jpg").write_bytes(b"old2")
            self.assertEqual(unique_path(target).name, "pic_2.jpg")
            self.assertEqual(target.read_bytes(), b"old")

    def test_symlink_never_returned(self):
        with tempfile.TemporaryDirectory() as tmp:
            outside = Path(tmp) / "outside.jpg"
            outside.write_bytes(b"x")
            link = Path(tmp) / "pic.jpg"
            link.symlink_to(outside)
            self.assertEqual(unique_path(link).name, "pic_1.jpg")


class DownloadIntegrityTests(unittest.TestCase):
    def test_hash_path_and_verified_flag(self):
        data = synthetic_png()
        session = session_with(
            [data], {"Content-Type": "image/png",
                     "Content-Length": str(len(data))}
        )
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "pic.png"
            seen = []
            meta = download_image(
                "https://example.com/pic.png", dest, session=session,
                progress_fn=lambda d, t: seen.append((d, t)),
            )
            self.assertEqual(meta["sha256"], hashlib.sha256(data).hexdigest())
            self.assertEqual(meta["path"], str(dest))
            self.assertTrue(meta["integrity_verified"])
            self.assertFalse(meta["duplicate"])
            self.assertEqual(seen[-1], (len(data), len(data)))
            self.assertEqual(sha256_file(dest), meta["sha256"])
            self.assertEqual(list(Path(tmp).glob("*.tmp")), [])

    def test_extension_corrected_to_real_format(self):
        data = synthetic_png()
        session = session_with([data])
        with tempfile.TemporaryDirectory() as tmp:
            meta = download_image(
                "https://example.com/pic.jpg", Path(tmp) / "profile_pic.jpg",
                session=session,
            )
            self.assertTrue(meta["path"].endswith("profile_pic.png"))
            self.assertTrue(meta["extension_corrected"])
            self.assertEqual(meta["content_type"], "image/png")
            self.assertFalse((Path(tmp) / "profile_pic.jpg").exists())

    def test_existing_file_never_overwritten(self):
        data = synthetic_png()
        session = session_with([data])
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "pic.png"
            dest.write_bytes(b"previous user file")
            meta = download_image(
                "https://example.com/pic.png", dest, session=session
            )
            self.assertEqual(dest.read_bytes(), b"previous user file")
            self.assertTrue(meta["path"].endswith("pic_1.png"))

    def test_identical_download_reported_as_duplicate(self):
        data = synthetic_png()
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "pic.png"
            download_image("https://example.com/pic.png", dest,
                           session=session_with([data]))
            meta = download_image("https://example.com/pic.png", dest,
                                  session=session_with([data]))
            self.assertTrue(meta["duplicate"])
            self.assertEqual(meta["path"], str(dest))
            self.assertEqual(len(list(Path(tmp).iterdir())), 1)

    def test_incomplete_download_discarded(self):
        data = synthetic_png()
        session = session_with(
            [data[:20]],
            {"Content-Type": "image/png",
             "Content-Length": str(len(data))},
        )
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "incomplete"):
                download_image("https://example.com/pic.png",
                               Path(tmp) / "pic.png", session=session)
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_corrupted_and_empty_and_unsupported_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                download_image(
                    "https://example.com/x.png", Path(tmp) / "x.png",
                    session=session_with([b"not an image at all"]),
                )
            with self.assertRaises(ValueError):
                download_image(
                    "https://example.com/x.png", Path(tmp) / "x.png",
                    session=session_with([]),
                )
            with self.assertRaisesRegex(ValueError, "unsupported media"):
                download_image(
                    "https://example.com/x.mp4", Path(tmp) / "x.mp4",
                    session=session_with(
                        [b"\x00\x00\x00\x18ftypmp42"],
                        {"Content-Type": "video/mp4"},
                    ),
                )
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_interrupted_stream_cleans_temp(self):
        def broken():
            yield synthetic_png()[:20]
            raise ConnectionError("dropped")

        response = MagicMock()
        response.headers = {"Content-Type": "image/png"}
        response.iter_content.return_value = broken()
        response.raise_for_status.return_value = None
        session = MagicMock()
        session.get.return_value = response
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ConnectionError):
                download_image("https://example.com/pic.png",
                               Path(tmp) / "pic.png", session=session,
                               retries=0)
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_streaming_many_chunks_bounded(self):
        data = synthetic_png() + b"\x00" * 200000
        chunks = [data[i:i + 4096] for i in range(0, len(data), 4096)]
        session = session_with(chunks)
        with tempfile.TemporaryDirectory() as tmp:
            meta = download_image("https://example.com/pic.png",
                                  Path(tmp) / "pic.png", session=session)
            self.assertEqual(meta["size_bytes"], len(data))
            self.assertEqual(meta["sha256"],
                             hashlib.sha256(data).hexdigest())

    def test_disk_full_guard(self):
        data = synthetic_png()
        session = session_with(
            [data], {"Content-Type": "image/png",
                     "Content-Length": str(len(data))}
        )
        usage = MagicMock()
        usage.free = 1
        with tempfile.TemporaryDirectory() as tmp:
            with patch("insta_eye.profile.shutil.disk_usage",
                       return_value=usage):
                with self.assertRaises(OSError) as ctx:
                    download_image("https://example.com/pic.png",
                                   Path(tmp) / "pic.png", session=session)
            self.assertEqual(ctx.exception.errno, errno.ENOSPC)
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_symlink_destination_not_followed(self):
        data = synthetic_png()
        with tempfile.TemporaryDirectory() as tmp:
            outside = Path(tmp) / "outside.png"
            outside.write_bytes(b"keep me")
            dest = Path(tmp) / "pic.png"
            dest.symlink_to(outside)
            meta = download_image("https://example.com/pic.png", dest,
                                  session=session_with([data]))
            self.assertEqual(outside.read_bytes(), b"keep me")
            self.assertTrue(meta["path"].endswith("pic_1.png"))


class VerifyNewFilesTests(unittest.TestCase):
    def test_new_changed_empty_and_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "old.jpg").write_bytes(b"old")
            before = directory_snapshot(folder)
            jpeg = (
                b"\xff\xd8\xff\xc0\x00\x11\x08\x01\xe0\x02\x80"
                b"\x03\x01\x22\x00\x02\x11\x01\x03\x11\x01"
                b"\xff\xda\x00\x08\x01\x01\x00\x00\x3f\x00\xfb"
                b"\xff\x00\xd2\xff\xd9"
            )
            (folder / "new.jpg").write_bytes(jpeg)
            (folder / "caption.txt").write_text(
                "caption", encoding="utf-8"
            )
            (folder / "corrupt.jpg").write_bytes(b"<html>error</html>")
            (folder / "empty.jpg").write_bytes(b"")
            (folder / "link.jpg").symlink_to(folder / "old.jpg")
            checks = {c["name"]: c for c in verify_new_files(folder, before)}
            self.assertTrue(checks["new.jpg"]["verified"])
            self.assertEqual(
                checks["new.jpg"]["sha256"],
                hashlib.sha256(jpeg).hexdigest(),
            )
            self.assertFalse(checks["caption.txt"]["verified"])
            self.assertEqual(
                checks["caption.txt"]["reason"], "not a media file"
            )
            self.assertFalse(checks["corrupt.jpg"]["verified"])
            self.assertFalse(checks["empty.jpg"]["verified"])
            self.assertFalse(checks["link.jpg"]["verified"])
            self.assertNotIn("old.jpg", checks)


class DownloadErrorCodeTests(unittest.TestCase):
    def test_stable_codes(self):
        cases = [
            (PermissionError("denied"), "IE-6005"),
            (OSError(errno.ENOSPC, "full"), "IE-6004"),
            (FileNotFoundError("gone"), "IE-6006"),
            (ValueError("incomplete download: received 1 of 2 bytes"),
             "IE-6003"),
            (ValueError("downloaded file is not a valid image"), "IE-6002"),
            (ValueError("unsupported media content type: video/mp4"),
             "IE-6001"),
        ]
        for exc, code in cases:
            info = classify_error(exc, module="downloader")
            self.assertEqual(info.code, code, exc)
            self.assertTrue(info.suggestion)
            self.assertEqual(info.module, "downloader")


if __name__ == "__main__":
    unittest.main()
