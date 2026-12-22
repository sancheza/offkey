# Contributing to offkey

## 1. Development Setup

**Requirements:** Python 3.11+, Git. The sender runs on macOS or Windows; the tests run on macOS, Windows and Linux.

```bash
git clone https://github.com/sancheza/offkey.git
cd offkey
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt -c constraints.txt
.venv/bin/pip install -e .
.venv/bin/python -m pytest
```

On Windows, use `.venv\Scripts\python -m pip` and `.venv\Scripts\python -m pytest`.

Tests run in random order. The run prints `Using --randomly-seed=N`; repeat that order with `--randomly-seed=N`.

Expected output ends with:

```
N passed
```

## 2. Repository Layout

| Path | Contents |
|:--- |:--- |
| `offkey`, `offkeyd` (`.cmd` on Windows) | Launchers that run the scripts with the folder's `.venv` |
| `scripts/` | Entry points: `offkey.py` (sender), `offkeyd.py` (target daemon), `ensure_env.py` (rebuilds the daemon's Python environment) |
| `core/` | Shared library: protocol, secure channel, key map, controller, client, daemon, capture, virtual keyboard |
| `tests/` | Unit and loopback tests |
| `config/` | Example configuration files |
| `systemd/` | Unit file, udev rule and module-load file for the Pi |
| `batocera/` | Service script for Batocera |
| `docs/` | Overview, requirements, architecture, usage and decision records |
| `.github/` | Issue forms and the CI workflow |

## 3. Pull Requests

1. Open an issue for any large change before starting.
2. Branch from `main`.
3. Add or update tests. `python -m pytest` must pass before you push.
4. Update `README.md`, the affected documents under `docs/`, and `CHANGELOG.md` for user-visible changes.
5. Keep each pull request to one change.

## 4. Conventions

| Area | Rule |
|:--- |:--- |
| Command line | Every script uses `argparse`, answers `-h/--help` and `-v/--version`, and exits through `sys.exit(main())`. |
| Imports | First-party modules are imported as modules by full package name (`from core import protocol`). No relative imports. |
| Scripts | Import third-party and first-party modules inside `main()` so `-h` and `-v` work without them. |
| Docstrings | Google style; annotate public function signatures. |
| Output | User-facing messages go to stdout. Fatal errors go to stderr with a non-zero exit status. |
| Errors | Handle specific exceptions. No catch-all `except:`. |
| Dependencies | Declared in `requirements.txt`. Never installed at runtime. |
| Logging | Never log key codes. Console output uses `core/log_format.py` (dev ADR 0020). |
| Secrets | Key files match `*.psk` or `*.key` and are ignored by git. Never commit one. |

## 5. Documentation

Documents follow the set in dev ADR 0039: `README.md` and `docs/overview.md`, `requirements.md`, `architecture.md`, `usage.md`. A fact lives in one document; others link to it. Update `docs/requirements.md` status when a check is run.
