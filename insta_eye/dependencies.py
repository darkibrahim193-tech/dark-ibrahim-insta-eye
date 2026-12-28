# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Dependency detection and installation diagnostics.

A dependency counts as ready only when the *active* interpreter can
actually import it and the installed version is inside the supported
range from ``requirements.txt``. This distinguishes the three real
failure modes users hit: package missing, package present but its
import fails, and an incompatible version installed (often because
``pip`` belonged to a different Python than the one running the
tool).
"""

from __future__ import annotations

import importlib
import importlib.metadata
import importlib.util
import os
import platform
import re
import shlex
import sys
from typing import Any, Callable, Dict, List, Optional, Tuple

# (distribution, import module, minimum, maximum exclusive, role)
# rich/pyfiglet only improve presentation: the tool runs without them
# through the plain-text fallback, so they are optional at runtime.
DEPENDENCIES: Tuple[Tuple[str, str, str, str, str], ...] = (
    ("instaloader", "instaloader", "4.13", "5", "required"),
    ("requests", "requests", "2.32.4", "3", "required"),
    ("rich", "rich", "13.7", "15", "optional"),
    ("pyfiglet", "pyfiglet", "0.8", "2", "optional"),
)


def _version_tuple(version: str) -> Tuple[int, ...]:
    """Numeric release tuple; pre-release suffixes are ignored."""
    match = re.match(r"\s*(\d+(?:\.\d+)*)", str(version or ""))
    if not match:
        return ()
    return tuple(int(part) for part in match.group(1).split("."))


def _padded(version: Tuple[int, ...], length: int) -> Tuple[int, ...]:
    return version + (0,) * max(0, length - len(version))


def version_in_range(version: str, minimum: str, maximum: str) -> bool:
    """True when ``minimum <= version < maximum`` (numeric compare)."""
    current = _version_tuple(version)
    if not current:
        return False
    low, high = _version_tuple(minimum), _version_tuple(maximum)
    size = max(len(current), len(low), len(high))
    return _padded(low, size) <= _padded(current, size) < _padded(high, size)


def install_command(executable: Optional[str] = None) -> str:
    """Interpreter-specific install command for the active Python."""
    python = executable or sys.executable or "python3"
    return f"{shlex.quote(python)} -m pip install -r requirements.txt"


def check_dependency(
    name: str,
    find_spec_fn: Callable[[str], Any] = importlib.util.find_spec,
    import_fn: Callable[[str], Any] = importlib.import_module,
    version_fn: Callable[[str], str] = importlib.metadata.version,
) -> Dict[str, Any]:
    """Check one dependency against the active interpreter.

    Status is one of ``ok``, ``missing``, ``import_error`` or
    ``version_mismatch``. The find/import/version callables are
    injectable so tests never depend on the host environment.
    """
    spec = next((d for d in DEPENDENCIES if d[0] == name), None)
    if spec is None:
        raise ValueError(f"unknown dependency: {name}")
    _, module, minimum, maximum, role = spec
    result: Dict[str, Any] = {
        "name": name,
        "module": module,
        "required": f">={minimum},<{maximum}",
        "version": None,
        "status": "missing",
        "detail": "",
        "role": role,
    }
    try:
        found = find_spec_fn(module)
    except (ImportError, ValueError, AttributeError) as exc:
        result["status"] = "import_error"
        result["detail"] = type(exc).__name__
        return result
    if found is None:
        return result
    try:
        import_fn(module)
    except Exception as exc:  # noqa: BLE001 - reported, not swallowed
        result["status"] = "import_error"
        result["detail"] = type(exc).__name__
        return result
    try:
        installed = version_fn(name)
    except Exception:  # noqa: BLE001 - broken metadata, import works
        # Importable but no distribution metadata (e.g. vendored copy):
        # the import works, so do not block the user on metadata.
        result["status"] = "ok"
        result["detail"] = "version metadata unavailable"
        return result
    result["version"] = installed
    if not version_in_range(installed, minimum, maximum):
        result["status"] = "version_mismatch"
        return result
    result["status"] = "ok"
    return result


def check_dependencies() -> List[Dict[str, Any]]:
    """Status of every declared dependency for this interpreter."""
    return [check_dependency(name) for name, *_ in DEPENDENCIES]


def dependency_ready(name: str) -> bool:
    """True only when the active interpreter can import ``name``."""
    return check_dependency(name)["status"] == "ok"


def dependency_error_message(name: str) -> str:
    """Actionable message naming the interpreter and the exact fix."""
    status = check_dependency(name)
    command = install_command()
    if status["status"] == "missing":
        reason = f"{name} is not installed for this Python"
    elif status["status"] == "import_error":
        reason = (
            f"{name} is present but fails to import "
            f"({status['detail']}) in this Python"
        )
    elif status["status"] == "version_mismatch":
        reason = (
            f"{name} {status['version']} is installed, but INSTA EYE "
            f"needs {status['required']}"
        )
    else:
        return f"{name} {status['version'] or ''} is ready.".strip()
    return (
        f"[IE-4001] {reason}.\n"
        f"Python in use: {sys.executable}\n"
        f"Install into this exact Python with:\n  {command}\n"
        "Then run the tool again with the same Python. "
        "Check the environment any time with: python3 main.py --diagnostics"
    )


def detect_environment(
    env: Optional[Dict[str, str]] = None,
    system: Optional[str] = None,
    machine: Optional[str] = None,
    prefix: Optional[str] = None,
) -> Dict[str, str]:
    """Identify Termux / NetHunter / Linux and normalize the arch.

    Detection uses only environment markers and platform facts; the
    arguments are injectable so tests can simulate each platform
    without a device. Unknown environments are reported honestly.
    """
    env = dict(os.environ if env is None else env)
    system = system if system is not None else platform.system()
    machine = machine if machine is not None else platform.machine()
    prefix = prefix if prefix is not None else sys.prefix
    arch = {"aarch64": "arm64", "arm64": "arm64", "x86_64": "x86_64",
            "amd64": "x86_64"}.get(machine.lower(), machine.lower() or "unknown")
    termux_prefix = env.get("PREFIX", "")
    if env.get("TERMUX_VERSION") or "com.termux" in termux_prefix:
        name = "Termux (Android)"
    elif (
        env.get("NETHUNTER") or "nethunter" in prefix.lower()
        or "kali" in env.get("HOSTNAME", "").lower()
        and system == "Linux" and arch == "arm64"
    ):
        name = "Kali NetHunter (rootless assumed)"
    elif system == "Linux":
        name = "Linux"
    else:
        name = system or "unknown"
    return {"environment": name, "architecture": arch, "system": system}


def _pip_version() -> str:
    """Installed pip version for this interpreter, or 'not found'."""
    try:
        return importlib.metadata.version("pip")
    except Exception:  # noqa: BLE001 - diagnostics must not crash
        return "not found"


def diagnostics() -> Dict[str, Any]:
    """Environment snapshot for ``--diagnostics`` (no secrets)."""
    _env = detect_environment()
    return {
        "python_version": platform.python_version(),
        "python_executable": sys.executable,
        "platform": platform.platform(),
        "machine": platform.machine(),
        "in_virtualenv": sys.prefix != getattr(sys, "base_prefix", sys.prefix),
        "environment": _env["environment"],
        "architecture": _env["architecture"],
        "pip_version": _pip_version(),
        "dependencies": check_dependencies(),
        "install_command": install_command(),
    }


def format_diagnostics(info: Optional[Dict[str, Any]] = None) -> str:
    """Plain-text diagnostics view (works without rich installed)."""
    info = info or diagnostics()
    lines = [
        "DARK IBRAHIM INSTA EYE - System Diagnostics",
        f"Python version : {info['python_version']}",
        f"Python in use  : {info['python_executable']}",
        f"Platform       : {info['platform']} ({info['machine']})",
        f"Virtualenv     : {'yes' if info['in_virtualenv'] else 'no'}",
        f"Environment    : {info.get('environment', 'unknown')} "
        f"({info.get('architecture', info['machine'])})",
        f"pip            : {info.get('pip_version', 'unknown')} "
        "(always install with python -m pip)",
        "",
        "Dependencies (checked in the Python above):",
    ]
    for dep in info["dependencies"]:
        version = dep["version"] or "-"
        detail = f" [{dep['detail']}]" if dep["detail"] else ""
        lines.append(
            f"  {dep['name']:<12} {dep['status']:<17} "
            f"installed={version} required={dep['required']}"
            f"{' (optional)' if dep.get('role') == 'optional' else ''}{detail}"
        )
    lines += ["", "Install / repair command:", f"  {info['install_command']}"]
    return "\n".join(lines)
