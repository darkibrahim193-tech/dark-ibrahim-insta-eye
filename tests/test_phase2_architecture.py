# Copyright (c) 2024-2026 DARK IBRAHIM. All rights reserved.
# INSTA EYE - Free Personal Use, Source-Available Proprietary License.
# See LICENSE. Commercial use, redistribution and rebranding require
# prior written permission from DARK IBRAHIM.
"""Phase 2 architecture tests: import integrity, boundaries, redaction.

These tests protect the module structure itself: every module imports
cleanly with no side effects, there are no circular imports, the menu
dispatch covers every documented option, log/error text redacts
credential-shaped values, and configuration precedence is stable.
"""

import ast
import io
import json
import logging
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = ROOT / "insta_eye"
MODULES = sorted(p.stem for p in PACKAGE.glob("*.py"))


def import_graph():
    """Relative-import graph of the insta_eye package."""
    graph = {}
    for path in PACKAGE.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        deps = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.level == 1 and node.module:
                deps.add(node.module.split(".")[0])
        graph[path.stem] = deps
    return graph


class ImportIntegrityTests(unittest.TestCase):
    def test_every_module_imports_in_fresh_interpreter(self):
        for name in MODULES:
            module = "insta_eye" if name == "__init__" else f"insta_eye.{name}"
            result = subprocess.run(
                [sys.executable, "-c", f"import {module}"],
                capture_output=True, text=True, cwd=str(ROOT), timeout=60,
            )
            self.assertEqual(result.returncode, 0, f"{module}: {result.stderr}")

    def test_no_circular_imports(self):
        graph = import_graph()

        def visit(node, path):
            for dep in graph.get(node, ()):
                self.assertNotIn(dep, path, f"circular import: {path + [dep]}")
                if dep in graph:
                    visit(dep, path + [dep])

        for name in graph:
            visit(name, [name])

    def test_import_creates_no_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run(
                [sys.executable, "-c", "import insta_eye.app"],
                capture_output=True, text=True, cwd=tmp, timeout=60,
                env={"PATH": "/usr/bin:/bin", "PYTHONPATH": str(ROOT)},
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_service_modules_do_not_import_cli_layer(self):
        # Presentation (app/ui) may depend on services, never the reverse.
        graph = import_graph()
        for service in ("config", "errors", "extract", "profile", "reports",
                        "session", "snapshots", "storage", "validation",
                        "compare", "dependencies", "username_intel"):
            self.assertNotIn("app", graph[service], service)
            self.assertNotIn("ui", graph[service], service)


class DispatchCoverageTests(unittest.TestCase):
    def test_dispatch_covers_menu_1_to_14_and_99(self):
        from insta_eye.app import InstaEyeApp
        from insta_eye.config import Config

        with tempfile.TemporaryDirectory() as tmp:
            app = InstaEyeApp(
                config=Config(report_dir=tmp, session_dir=tmp),
                config_path=Path(tmp) / "config.json",
                input_fn=lambda prompt="": "99",
            )
            modules = app.modules
        self.assertEqual(
            sorted(modules, key=int),
            [str(n) for n in range(1, 15)],
        )
        self.assertTrue(all(callable(fn) for fn in modules.values()))


class RedactionTests(unittest.TestCase):
    def test_redact_text_masks_credential_shapes(self):
        from insta_eye.errors import redact_text

        text = redact_text(
            "password=hunter2 token: abc123 cookie=xyz "
            "Authorization: Bearer secrettoken otp=123456 normal words"
        )
        for secret in ("hunter2", "abc123", "xyz", "secrettoken", "123456"):
            self.assertNotIn(secret, text)
        self.assertIn("[redacted]", text)
        self.assertIn("normal words", text)

    def test_map_error_does_not_echo_secrets(self):
        from insta_eye.errors import map_error

        category, message = map_error(RuntimeError("failed password=hunter2"))
        self.assertEqual(category, "error")
        self.assertNotIn("hunter2", message)

    def test_logging_filter_redacts_records(self):
        from insta_eye.errors import SensitiveDataFilter

        stream = io.StringIO()
        handler = logging.StreamHandler(stream)
        handler.addFilter(SensitiveDataFilter())
        log = logging.getLogger("insta_eye.test_redaction")
        log.handlers = [handler]
        log.setLevel(logging.DEBUG)
        log.propagate = False
        log.warning("login failed password=%s", "hunter2")
        output = stream.getvalue()
        self.assertNotIn("hunter2", output)
        self.assertIn("[redacted]", output)


class ConfigPrecedenceTests(unittest.TestCase):
    def test_defaults_then_file_then_environment(self):
        from insta_eye.config import load_config

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            # Defaults only.
            cfg = load_config(path, environ={})
            self.assertEqual(cfg.posts_limit, 5)
            self.assertEqual(cfg.log_level, "WARNING")
            # File beats defaults.
            path.write_text(
                json.dumps({"posts_limit": 9, "log_level": "INFO"}),
                encoding="utf-8",
            )
            cfg = load_config(path, environ={})
            self.assertEqual(cfg.posts_limit, 9)
            self.assertEqual(cfg.log_level, "INFO")
            # Environment beats file; values are still validated/clamped.
            cfg = load_config(path, environ={
                "INSTA_EYE_POSTS_LIMIT": "999",
                "INSTA_EYE_LOG_LEVEL": "debug",
            })
            self.assertEqual(cfg.posts_limit, 50)
            self.assertEqual(cfg.log_level, "DEBUG")

    def test_environment_junk_falls_back_safely(self):
        from insta_eye.config import load_config

        cfg = load_config(
            Path("/nonexistent/config.json"),
            environ={"INSTA_EYE_POSTS_LIMIT": "not-a-number",
                     "INSTA_EYE_LOG_LEVEL": "LOUD"},
        )
        self.assertEqual(cfg.posts_limit, 5)
        self.assertEqual(cfg.log_level, "WARNING")


class ErrorClassificationTests(unittest.TestCase):
    def test_categories_are_consistent(self):
        from insta_eye.errors import map_error

        class LoginRequiredException(Exception):
            pass

        class TooManyRequestsException(Exception):
            pass

        self.assertEqual(map_error(LoginRequiredException())[0], "login_required")
        self.assertEqual(map_error(TooManyRequestsException())[0], "rate_limited")
        self.assertEqual(map_error(TimeoutError())[0], "timeout")
        self.assertEqual(map_error(ConnectionError())[0], "connection")
        self.assertEqual(map_error(ValueError("x"))[0], "error")


if __name__ == "__main__":
    unittest.main()
