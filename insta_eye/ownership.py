# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Ownership watermark, copyright manifest and signature check.

Same policy as SafePhone BD, adapted for a Python terminal tool:

- ``COPYRIGHT-MANIFEST.json`` at the project root records the
  SHA-256 fingerprint of every first-party file.  If a covered
  file is changed or removed (for example to strip the copyright
  notices or rebrand the tool), verification reports
  ``MODIFIED COPY`` instead of ``ATTRIBUTION INTACT``.
- ``COPYRIGHT-SIGNATURE.json`` (optional, created by the owner)
  carries an Ed25519 signature over the manifest bytes, made
  with the owner's own private key, which never leaves the
  owner's device.  Without it the status is honestly reported
  as ``RELEASE SIGNATURE NOT VERIFIED``; this module never
  claims an official verified release without a signature that
  verifies against the pinned owner key fingerprint.

Verification is local and read-only: no network, no telemetry,
no destructive anti-tamper behaviour.  The tool keeps working
whatever the status; the status only states what the evidence
shows.
"""

from __future__ import annotations

import base64
import hashlib
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence

from . import __version__

OWNER = "DARK IBRAHIM"
PROJECT = "INSTA EYE"
COPYRIGHT_NOTICE = "\u00a9 DARK IBRAHIM \u2014 All Rights Reserved."
LICENSE_NAME = (
    "INSTA EYE \u2014 Free Personal Use, "
    "Source-Available Proprietary License"
)
LICENSE_IDENTIFIER = "CUSTOM-PROPRIETARY"
MANIFEST_NAME = "COPYRIGHT-MANIFEST.json"
SIGNATURE_NAME = "COPYRIGHT-SIGNATURE.json"

# SHA-256 fingerprint (hex) of the owner's Ed25519 public key in
# SubjectPublicKeyInfo DER form.  Set when the owner creates the
# official signing key and publishes the fingerprint; until then
# no signature can be reported as the official one.
EXPECTED_PUBLIC_KEY_FINGERPRINT: Optional[str] = None

_MANIFEST_DIRS = ("insta_eye", "tests", "assets")
_MANIFEST_SUFFIXES = {".py", ".md", ".toml", ".txt", ".png", ".jpg"}
_EXCLUDED_NAMES = {MANIFEST_NAME, SIGNATURE_NAME}


def project_root() -> Path:
    """Project root: the parent of this package directory."""
    return Path(__file__).resolve().parent.parent


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _manifest_files(root: Path) -> List[Path]:
    files: List[Path] = []
    for entry in sorted(root.iterdir()):
        if entry.is_file() and entry.name not in _EXCLUDED_NAMES:
            if entry.name == "LICENSE" or entry.suffix in _MANIFEST_SUFFIXES:
                files.append(entry)
    for dirname in _MANIFEST_DIRS:
        directory = root / dirname
        if not directory.is_dir():
            continue
        for entry in sorted(directory.rglob("*")):
            if (
                entry.is_file()
                and "__pycache__" not in entry.parts
                and entry.suffix in _MANIFEST_SUFFIXES
            ):
                files.append(entry)
    return sorted(files, key=lambda p: p.relative_to(root).as_posix())


def build_manifest(root: Optional[Path] = None) -> Dict[str, object]:
    """Build the copyright manifest for the tree at ``root``."""
    base = Path(root) if root is not None else project_root()
    files = {
        path.relative_to(base).as_posix(): _sha256(path.read_bytes())
        for path in _manifest_files(base)
    }
    return {
        "owner": OWNER,
        "project": PROJECT,
        "version": __version__,
        "copyright": COPYRIGHT_NOTICE,
        "license": LICENSE_NAME,
        "license_identifier": LICENSE_IDENTIFIER,
        "notice_version": 1,
        "hash_algorithm": "SHA-256",
        "files": files,
    }


def write_manifest(root: Optional[Path] = None) -> Path:
    """Write ``COPYRIGHT-MANIFEST.json`` and return its path."""
    base = Path(root) if root is not None else project_root()
    target = base / MANIFEST_NAME
    payload = json.dumps(build_manifest(base), indent=2, sort_keys=True)
    target.write_text(payload + "\n", encoding="utf-8")
    return target


@dataclass
class OwnershipStatus:
    attribution: str  # ATTRIBUTION INTACT / MODIFIED COPY / UNVERIFIED
    signature: str  # see verify_ownership()
    checked: int = 0
    mismatched: List[str] = field(default_factory=list)
    missing: List[str] = field(default_factory=list)
    detail: str = ""

    @property
    def summary(self) -> str:
        return f"{self.attribution} \u2014 {self.signature}"


# --- Ed25519 verification (RFC 8032, pure Python, verify only) ---

_Q = 2**255 - 19
_L = 2**252 + 27742317777372353535851937790883648493
_D = (-121665 * pow(121666, _Q - 2, _Q)) % _Q
_I = pow(2, (_Q - 1) // 4, _Q)


def _xrecover(y: int) -> int:
    xx = (y * y - 1) * pow(_D * y * y + 1, _Q - 2, _Q)
    x = pow(xx, (_Q + 3) // 8, _Q)
    if (x * x - xx) % _Q != 0:
        x = (x * _I) % _Q
    if (x * x - xx) % _Q != 0:
        raise ValueError("point is not on the curve")
    return x


_BY = (4 * pow(5, _Q - 2, _Q)) % _Q
_BX = _xrecover(_BY)
if _BX & 1:  # base point x coordinate is even
    _BX = _Q - _BX
_BASE = (_BX, _BY)


def _edwards(p, q):
    x1, y1 = p
    x2, y2 = q
    denom = pow(1 + _D * x1 * x2 * y1 * y2, _Q - 2, _Q)
    x3 = (x1 * y2 + x2 * y1) * denom % _Q
    denom = pow(1 - _D * x1 * x2 * y1 * y2, _Q - 2, _Q)
    y3 = (y1 * y2 + x1 * x2) * denom % _Q
    return x3, y3


def _scalarmult(p, e: int):
    if e == 0:
        return 0, 1
    q = _scalarmult(p, e // 2)
    q = _edwards(q, q)
    if e & 1:
        q = _edwards(q, p)
    return q


def _decode_point(data: bytes):
    if len(data) != 32:
        raise ValueError("encoded point must be 32 bytes")
    y = int.from_bytes(data, "little") & ((1 << 255) - 1)
    sign = data[31] >> 7
    if y >= _Q:
        raise ValueError("encoded point out of range")
    x = _xrecover(y)
    if x & 1 != sign:
        x = _Q - x
    return x, y


def ed25519_verify(signature: bytes, message: bytes, public_key: bytes) -> bool:
    """Return True iff ``signature`` is a valid Ed25519 signature."""
    try:
        if len(signature) != 64 or len(public_key) != 32:
            return False
        r_point = _decode_point(signature[:32])
        a_point = _decode_point(public_key)
        s_value = int.from_bytes(signature[32:], "little")
        if s_value >= _L:
            return False
        digest = hashlib.sha512(signature[:32] + public_key + message).digest()
        k_value = int.from_bytes(digest, "little") % _L
        left = _scalarmult(_BASE, s_value)
        right = _edwards(r_point, _scalarmult(a_point, k_value))
        return left == right
    except (ValueError, ArithmeticError):
        return False


def _signature_status(base: Path, manifest_bytes: bytes) -> str:
    sig_path = base / SIGNATURE_NAME
    if not sig_path.is_file():
        return "RELEASE SIGNATURE NOT VERIFIED"
    try:
        record = json.loads(sig_path.read_text(encoding="utf-8"))
        if record.get("owner") != OWNER or record.get("project") != PROJECT:
            return "SIGNATURE INVALID"
        if record.get("algorithm") != "Ed25519":
            return "SIGNATURE INVALID"
        if record.get("manifest_sha256") != _sha256(manifest_bytes):
            return "SIGNATURE INVALID"
        spki = base64.b64decode(record["public_key_spki_base64"], validate=True)
        signature = base64.b64decode(record["signature_base64"], validate=True)
    except (OSError, ValueError, KeyError, TypeError):
        return "SIGNATURE INVALID"
    fingerprint = _sha256(spki)
    if record.get("public_key_fingerprint_sha256") != fingerprint:
        return "SIGNATURE INVALID"
    # Ed25519 SubjectPublicKeyInfo ends with the 32-byte raw key.
    if len(spki) < 32 or not ed25519_verify(signature, manifest_bytes, spki[-32:]):
        return "SIGNATURE INVALID"
    if EXPECTED_PUBLIC_KEY_FINGERPRINT is None:
        return "SIGNATURE VALID - KEY NOT PINNED"
    if fingerprint != EXPECTED_PUBLIC_KEY_FINGERPRINT:
        return "SIGNATURE INVALID"
    return "OFFICIAL SIGNATURE VERIFIED"


def verify_ownership(root: Optional[Path] = None) -> OwnershipStatus:
    """Verify attribution and (if present) the release signature."""
    base = Path(root) if root is not None else project_root()
    manifest_path = base / MANIFEST_NAME
    if not manifest_path.is_file():
        return OwnershipStatus(
            attribution="UNVERIFIED",
            signature="RELEASE SIGNATURE NOT VERIFIED",
            detail=f"{MANIFEST_NAME} is missing.",
        )
    try:
        manifest_bytes = manifest_path.read_bytes()
        manifest = json.loads(manifest_bytes.decode("utf-8"))
        files = manifest["files"]
        if manifest.get("owner") != OWNER or not isinstance(files, dict):
            raise ValueError("manifest owner mismatch")
    except (OSError, ValueError, KeyError, TypeError, UnicodeDecodeError):
        return OwnershipStatus(
            attribution="UNVERIFIED",
            signature="RELEASE SIGNATURE NOT VERIFIED",
            detail=f"{MANIFEST_NAME} is unreadable or invalid.",
        )
    mismatched: List[str] = []
    missing: List[str] = []
    for relative, expected in sorted(files.items()):
        target = base / relative
        if not target.is_file():
            missing.append(relative)
        elif _sha256(target.read_bytes()) != expected:
            mismatched.append(relative)
    signature = _signature_status(base, manifest_bytes)
    if mismatched or missing:
        return OwnershipStatus(
            attribution="MODIFIED COPY",
            signature=signature,
            checked=len(files),
            mismatched=mismatched,
            missing=missing,
            detail="Covered files differ from the copyright manifest.",
        )
    return OwnershipStatus(
        attribution="ATTRIBUTION INTACT",
        signature=signature,
        checked=len(files),
        detail="All covered files match the copyright manifest.",
    )


def ownership_lines(root: Optional[Path] = None) -> List[str]:
    """Short status lines for the About screen (phone width)."""
    status = verify_ownership(root)
    lines = [
        COPYRIGHT_NOTICE,
        f"Ownership: {status.attribution}",
    ]
    if status.signature == "RELEASE SIGNATURE NOT VERIFIED":
        lines.extend(["Signature: RELEASE SIGNATURE", "NOT VERIFIED"])
    else:
        lines.append(f"Signature: {status.signature}")
    lines.append(f"Manifest files checked: {status.checked}")
    return lines


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if "--write-manifest" in args:
        target = write_manifest()
        print(f"Wrote {target}")
        return 0
    status = verify_ownership()
    print(f"{PROJECT} ownership: {status.summary}")
    print(f"Files checked: {status.checked}")
    for name in status.mismatched:
        print(f"MODIFIED: {name}")
    for name in status.missing:
        print(f"MISSING: {name}")
    print(COPYRIGHT_NOTICE)
    return 0 if status.attribution == "ATTRIBUTION INTACT" else 1


if __name__ == "__main__":
    raise SystemExit(main())
