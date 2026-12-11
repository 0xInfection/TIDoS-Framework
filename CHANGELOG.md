# Changelog

All notable changes to TIDoS-Framework are documented here. The format is
loosely based on [Keep a Changelog](https://keepachangelog.com/), and the
project aims to follow semantic versioning.

## [3.0] - 2026-12-10

A full Python 3 rewrite of the framework. TIDoS now installs as a standard
Python package, runs on Python 3.11+, and ships a console plus a scriptable
command-line interface. This release modernizes every phase, replaces the
original interactive-only workflow with an unattended "Auto-Awesome" mode, and
adds continuous integration that builds and tests the framework on clean Linux.

### Added

- **Packaging & entry point** — `pyproject.toml` with a real `tidos` console
  script, pinned dependency bounds, and `beautifulsoup4` used directly.
- **Command-line interface** — path-addressed module execution, `--check`
  (environment/doctor), `--list` and `--results` readers, `--json` output for
  `--list`/`--results`, and a `--no-colours` flag plus an interactive colour
  toggle.
- **Unattended Auto-Awesome (run-all)** — every module now has sensible
  defaults so a whole phase runs without prompts, with an exploit guard that
  skips destructive modules unless explicitly configured.
- **New vulnerability scanners** — SSTI, NoSQLi, SSRF, XXE and JWT, plus
  hardened injection-scanner timing with a `THROTTLE` control and a wider diff
  window.
- **OSINT enrichment** — passive subdomain and DNS sources, IP/network/threat
  recon from free providers, and improved information-disclosure detection.
- **Post-exploitation & aid** — string decoder, hash identifier/cracker, and a
  reverse-shell generator with transport encoding and obfuscation (for
  authorized testing only).
- **Update checker** — startup check that tracks GitHub **release tags** with a
  correct version comparison.
- **Continuous integration** — GitHub Actions matrix across Python 3.11/3.12/
  3.13, a Docker build smoke-test, and a reproducible Ubuntu clean-room job that
  runs the full suite as root, boots the console, and verifies a built wheel
  ships every module.
- **Test suite** — a deliberately-vulnerable fixture site plus coverage for CLI
  modes, the findings database/data-bus, OSINT enrichments, Auto-Awesome
  auto-mode, and the update check.
- **Documentation** — rewritten README, installation/setup guides, a Docker
  guide, a CLI usage guide, and a refreshed man page.

### Changed

- Every phase rewritten for Python 3: OSINT & footprinting, scanning &
  enumeration, vulnerability analysis, and exploitation/post-exploitation/aid.
- Shared Python 3 module kit and common scanning engines.
- Cross-module subdomain/endpoint handoff now flows through the findings
  database instead of temporary log files.
- `os.system` calls replaced with `subprocess`/`shutil`; macOS supported.
- WAF fingerprinting now uses `wafw00f`.
- Output stripped of raw ANSI escapes while keeping styled banners; refreshed
  startup banner and logo.
- The `tidconsole.py` entry point was renamed to `tidos.py`.

### Fixed

- Packaging regression where `find_packages()` dropped module directories that
  lacked an `__init__.py`, so an installed `tidos` could not find all modules.
- Update check no longer reports a false "update available" when a single
  version component is lower; comparison is left-to-right and padded.
- `run_tool` survives transient subprocess `OSError` instead of crashing.
- Information-disclosure SSN gate anchored against partial-word false positives.
- ReDoS and detection-quality fixes in the SSTI/NoSQLi scanners; CLI dispatch
  and general robustness follow-ups.

### Removed

- Dead and orphaned install-era scripts that ran destructive git commands at
  import time, along with other dead code and fork-maintainer references.
- Tracked runtime artifacts (the findings database and compiled bytecode) are
  no longer committed.

[3.0]: https://github.com/0xInfection/TIDoS-Framework/releases/tag/v3.0
