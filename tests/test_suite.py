#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
#-:-:-:-:-:-:-:-:-:-:-:-:#
#    TIDoS Framework     #
#-:-:-:-:-:-:-:-:-:-:-:-:#

# This module requires TIDoS Framework
# https://github.com/0xInfection/TIDoS-Framework

"""Pytest entry point for the TIDoS test suite.

The suite also runs standalone via `python tests/run.py` (its own coloured
runner); this wrapper lets `pytest` discover and run the exact same checks so
CI and local `pytest` share one source of truth. Each section function in
tests/run.py returns (passed, failed) and prints per-check PASS/FAIL lines,
so here we just assert that no check failed and let the captured output show
the detail on failure.
"""
from __future__ import annotations

import pytest

from tests import run


@pytest.fixture(scope="session")
def site():
    """One vulnerable-site server shared by the tests that need it."""
    from tests.vulnsite import VulnSite
    with VulnSite() as s:
        yield s


def _ok(result) -> None:
    passed, failed = result
    assert failed == 0, f"{failed} of {passed + failed} check(s) failed (see captured output above)"


def test_deep_detection_cases(site):
    _ok(run.run_cases(site, run.CASES, ""))


def test_https_detection_cases(site):
    if not site.https_available:
        pytest.skip("HTTPS unavailable (no openssl)")
    _ok(run.run_cases(site, run.HTTPS_CASES, ""))


def test_contract_smoke():
    passed, failed, _helpers = run.contract_smoke("")
    assert failed == 0, f"{failed} module(s) failed the contract check"


def test_cli():
    _ok(run.cli_tests(""))


def test_database_and_bus():
    _ok(run.db_tests(""))


def test_subdomain_sources():
    _ok(run.sources_tests(""))


def test_osint_enrichment():
    _ok(run.osint_tests(""))


def test_active_recon():
    _ok(run.active_tests(""))


def test_scanning():
    _ok(run.scan_tests(""))


def test_infodisclose():
    _ok(run.infodisc_tests(""))


def test_aid():
    _ok(run.aid_tests(""))


def test_scanner_engines():
    _ok(run.scanner_tests(""))


def test_runall_auto_mode():
    _ok(run.runall_tests(""))


def test_update_check():
    _ok(run.update_tests(""))
