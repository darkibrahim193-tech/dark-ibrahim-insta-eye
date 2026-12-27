# Development Guide — DARK IBRAHIM INSTA EYE v5.1.0

## Development setup

```
git clone https://github.com/darkibrahim193-tech/dark-ibrahim-insta-eye.git
```

```
cd dark-ibrahim-insta-eye
```

```
python3 -m venv .venv && source .venv/bin/activate
```

```
python3 -m pip install -r requirements.txt
```

Developer-only quality tools (not runtime dependencies):

```
python3 -m pip install ruff mypy
```

Verify the environment the tool will actually use:

```
python3 main.py --diagnostics
```

## Tests

Full suite (synthetic data and mocks only, no network):

```
python3 -m unittest discover -s tests -v
```

One targeted test file, for example the documentation checks:

```
python3 -m unittest tests.test_phase9_docs -v
```

## Lint and type checking

Configuration lives in `pyproject.toml` (Ruff targets Python 3.9
syntax; Mypy checks the package and entry point):

```
ruff check insta_eye main.py tests
```

```
mypy insta_eye main.py
```

## Adding a module

1. Put the logic in a focused module under `insta_eye/` with type
   hints and docstrings on public functions.
2. Validate all user input through `insta_eye/validation.py` and
   confine every output path inside the report directory.
3. Classify failures through `insta_eye/errors.py` so messages stay
   clear, coded and free of secrets.
4. Wire the handler into the dispatch table in `insta_eye/app.py`
   and the menu in `insta_eye/ui.py` — every visible menu item must
   perform its advertised function.
5. Add tests with synthetic data and mocks; never use real accounts
   or live network calls in tests.
6. Update [USAGE.md](USAGE.md), [README.md](README.md) and
   [CHANGELOG.md](CHANGELOG.md) in the same change.

## Adding tests

- Name files `tests/test_<area>.py` and use `unittest`.
- Mock Instaloader and HTTP responses; fixtures stay synthetic.
- Cover the failure paths too: invalid input, restricted fields,
  timeouts, rate limits, corrupted local files.
- Keep assertions meaningful — never weaken a test to make it pass.

## Updating documentation

- Documentation describes the actual implementation. Verify every
  command against the real CLI (`python3 main.py --help`) before
  writing it down.
- Keep the version string, menu numbers and test-count badge in sync
  with the code; `tests/test_phase9_docs.py` checks these.
- English only in code, menu, output and documentation.
- Public information only: never document or imply private email or
  phone extraction. Module 5 is the Public Contact Analyzer.

## Diagnosing dependency problems

```
python3 main.py --diagnostics
```

It names the interpreter, environment, architecture and each
dependency's state (`ok`, `missing`, `import_error`,
`version_mismatch`), and prints the exact repair command. Always
install with `python3 -m pip` so packages land in the Python that
runs the tool. See [TROUBLESHOOTING.md](TROUBLESHOOTING.md).

## Release discipline

Development happens locally first. Uploads, tags and releases happen
only on the project owner's explicit instruction; there is no
automation that publishes anything.

---

Developer: **DARK IBRAHIM** — https://github.com/darkibrahim193-tech —
Telegram @Hunter_1B4H14
