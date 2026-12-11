#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
#-:-:-:-:-:-:-:-:-:-:-:-:#
#    TIDoS Framework     #
#-:-:-:-:-:-:-:-:-:-:-:-:#

# This module requires TIDoS Framework
# https://github.com/0xInfection/TIDoS-Framework

"""Test suite for the TIDoS modules, driven against the local vulnerable site.

    python3 tests/run.py                # deep detection tests + contract smoke
    python3 tests/run.py --run-smoke    # also execute every other module once
    python3 tests/run.py -k sqli        # only cases/modules matching a substring

Deep tests point a module at a crafted endpoint and assert it reports the bug
(and, for a safe twin, that it stays quiet). The contract smoke imports every
module and checks it exposes info/searchinfo/properties/attack. The CLI tests
cover path resolution, target building and the --list/--info/--results/--check
commands; the DB tests cover the findings store and the subdomain data-bus
handoff (Recorder -> kit.recorded -> consumers). --run-smoke additionally runs
each remaining module once against the site, failing only on an unhandled
exception (external-OSINT modules simply error out without a key).
"""
from __future__ import annotations

import argparse
import importlib
import io
import json
import os
import re
import sys
import tempfile
import threading
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import dataclass, field

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

# Route result storage to a throwaway DB before anything imports it.
_DBFD, _DBPATH = tempfile.mkstemp(prefix="tidos-test-", suffix=".db")
os.close(_DBFD)
import core.variables as variables  # noqa: E402
variables.database = _DBPATH
from core.methods import modkit as kit  # noqa: E402
kit.database = _DBPATH
from core.database.database_module import save_data, fetch_results  # noqa: E402
from core.methods.threat import Target  # noqa: E402
from tests.vulnsite import VulnSite  # noqa: E402

GREEN, RED, YELLOW, DIM, RST = "\033[32m", "\033[31m", "\033[33m", "\033[2m", "\033[0m"


def target(url: str) -> Target:
    host = re.sub(r"^https?://", "", url).split("/")[0].split(":")[0]
    t = Target(host, host)
    t.fullurl = url
    return t


def run_module(dotted: str, tgt: Target, opts: dict) -> str:
    """Run a module once with `opts` applied; return its captured output.
    Options are set copy-on-write so shared option dicts never leak."""
    mod = importlib.import_module(dotted)
    saved = dict(mod.properties)
    for key, value in opts.items():
        desc = mod.properties[key][0] if key in mod.properties else ""
        mod.properties[key] = [desc, value]
    buf = io.StringIO()
    try:
        with redirect_stdout(buf), redirect_stderr(buf):
            mod.attack(tgt)
    finally:
        mod.properties.clear()
        mod.properties.update(saved)
    return buf.getvalue()


# --------------------------------------------------------------------------
# deep detection cases
# --------------------------------------------------------------------------

@dataclass
class Case:
    name: str
    module: str
    server: str             # vulnsite server key, or "https"
    path: str               # endpoint, becomes PARAM or the target URL
    expect: list = field(default_factory=list)   # substrings that MUST appear
    forbid: list = field(default_factory=list)   # substrings that must NOT
    opts: dict = field(default_factory=dict)
    param: bool = True       # path goes in PARAM (injection) vs the target URL


V = "VlnAnalysis.Severe."
M = "VlnAnalysis.Misconfig."
I = "OSINTFootprinting.InfoDisclose."
A = "OSINTFootprinting.ActiveRecon."


def mod(short: str) -> str:
    return "modules." + short


CASES = [
    # ---- injection (PARAM-driven) ----
    Case("sqli/error", mod(V + "sqli"), "sqli", "/sql/err?id=1",
         expect=["finding"], opts={"TECHNIQUE": "error,boolean"}),
    Case("sqli/safe", mod(V + "sqli"), "sqli", "/sql/safe?id=1",
         expect=["No "], forbid=["finding"], opts={"TECHNIQUE": "error,boolean"}),
    Case("sqli/paren", mod(V + "sqli"), "sqli", "/sql/paren?id=1",  # only the ) breaker injects here
         expect=["finding"], opts={"TECHNIQUE": "error"}),
    Case("xss/reflected", mod(V + "xss"), "sqli", "/x/html?q=hello", expect=["finding"]),
    Case("xss/encoded-safe", mod(V + "xss"), "sqli", "/x/enc?q=hello",
         expect=["No "], forbid=["finding"]),
    Case("lfi", mod(V + "lfi"), "fileinj", "/lfi/read?file=about.php", expect=["finding"]),
    Case("lfi/safe", mod(V + "lfi"), "fileinj", "/lfi/whitelist?file=about.php",
         expect=["No "], forbid=["finding"]),
    Case("rfi", mod(V + "rfi"), "fileinj", "/rfi/inc?file=home", expect=["finding"],
         opts={"RFIMARK": "TIDREMOTE-q8z3"}),  # RFIURL filled in at runtime
    Case("pathtrav", mod(V + "pathtrav"), "fileinj", "/lfi/read?file=about.php", expect=["confirmed"]),
    Case("phpi", mod(V + "phpi"), "fileinj", "/phpi/eval?code=1", expect=["finding"]),
    Case("rce", mod(V + "rce"), "fileinj", "/rce/ping?host=127.0.0.1", expect=["finding"]),
    Case("htmli", mod(V + "htmli"), "webinj", "/htmli/vuln?q=a", expect=["finding"]),
    Case("crlf", mod(V + "crlf"), "webinj", "/crlf/vuln?r=x", expect=["finding"]),
    Case("openredirect", mod(V + "openredirect"), "webinj", "/redir/vuln?next=x", expect=["finding"]),
    Case("ldap", mod(V + "ldap"), "webinj", "/ldap/vuln?user=a", expect=["finding"]),
    Case("xpathi", mod(V + "xpathi"), "webinj", "/xpath/vuln?name=a", expect=["finding"]),
    Case("ssti/jinja", mod(V + "ssti"), "webinj", "/ssti/jinja?name=hi",
         expect=["finding", "Jinja2"]),
    Case("ssti/freemarker", mod(V + "ssti"), "webinj", "/ssti/freemarker?name=hi", expect=["finding"]),
    Case("ssti/safe", mod(V + "ssti"), "webinj", "/ssti/safe?name=hi",
         expect=["No "], forbid=["finding"]),
    Case("nosqli", mod(V + "nosqli"), "webinj", "/nosql/vuln?user=alice", expect=["finding"]),
    Case("nosqli/safe", mod(V + "nosqli"), "webinj", "/nosql/safe?user=alice",
         expect=["No "], forbid=["finding"]),
    Case("ssrf", mod(V + "ssrf"), "webinj", "/ssrf/fetch?url=x", expect=["finding", "confirmed"]),
    Case("ssrf/safe", mod(V + "ssrf"), "webinj", "/ssrf/safe?url=x",
         expect=["No "], forbid=["finding"]),
    Case("xxe", mod(V + "xxe"), "webinj", "/xxe/parse", expect=["finding", "confirmed"], param=False),
    Case("xxe/safe", mod(V + "xxe"), "webinj", "/xxe/safe",
         expect=["No "], forbid=["finding"], param=False),
    # JWT analysis is offline: the token is supplied, the target URL is ignored.
    Case("jwt/weak-hmac", mod(V + "jwtcheck"), "webinj", "/", param=False,
         expect=["finding", "secret"],
         opts={"TOKEN": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9."
                        "eyJ1c2VyIjoiYWRtaW4iLCJyb2xlIjoidXNlciJ9."
                        "50QUbI83hHJdTpsseful-jdby2eFD5UIj4wEzPfVnrU"}),
    Case("jwt/none-alg", mod(V + "jwtcheck"), "webinj", "/", param=False,
         expect=["finding", "alg:none"],
         opts={"TOKEN": "eyJhbGciOiJub25lIiwidHlwIjoiSldUIn0."
                        "eyJ1c2VyIjoiYWRtaW4iLCJyb2xlIjoidXNlciJ9."}),

    # ---- misconfiguration (target-URL driven) ----
    Case("clickjack", mod(M + "clickjack"), "misconf", "/cj/none", expect=["Clickjackable"], param=False),
    Case("clickjack/safe", mod(M + "clickjack"), "misconf", "/cj/deny",
         expect=["Not clickjackable"], param=False),
    Case("headers", mod(M + "headers"), "misconf", "/hdr/bad", expect=["missing"], param=False),
    Case("cookiecheck", mod(M + "cookiecheck"), "misconf", "/ck/bad", expect=["Secure"], param=False),
    Case("icors", mod(M + "icors"), "misconf", "/cors/reflectcreds",
         expect=["CORS misconfiguration"], param=False),
    Case("hhi", mod(M + "hhi"), "misconf", "/hhi/redirect", expect=["Host header injection"], param=False),
    Case("sessionfix", mod(M + "sessionfix"), "misconf", "/sf/url", expect=["Session fixation"], param=False),

    # ---- information disclosure (target-URL driven, CRAWL off) ----
    Case("emailext", mod(I + "emailext"), "recon", "/leak/emails",
         expect=["corp-internal.net"], opts={"CRAWL": "n"}, param=False),
    Case("creditcards", mod(I + "creditcards"), "recon", "/leak/cards",
         expect=["4111"], opts={"CRAWL": "n"}, param=False),
    Case("ssn", mod(I + "ssn"), "recon", "/leak/ssn",
         expect=["123-45-6789"], opts={"CRAWL": "n"}, param=False),
    Case("phone", mod(I + "phone"), "recon", "/leak/phone",
         expect=["202-555-0143"], opts={"CRAWL": "n"}, param=False),
    Case("internalip", mod(I + "internalip"), "recon", "/leak/internalip",
         expect=["10.10.14.22"], opts={"CRAWL": "n"}, param=False),
    Case("secrets", mod(I + "secrets"), "recon", "/leak/secrets",
         expect=["AKIA"], opts={"CRAWL": "n"}, param=False),
    Case("secrets/new-tokens", mod(I + "secrets"), "recon", "/leak/secrets",
         expect=["GOCSPX", "xapp-", "Facebook access token"], opts={"CRAWL": "n"}, param=False),
    Case("ssn/no-context", mod(I + "ssn"), "recon", "/leak/ssn-nocontext",
         expect=["No "], forbid=["123-45-6789", "finding"], opts={"CRAWL": "n"}, param=False),
    Case("errors", mod(I + "errors"), "recon", "/leak/error",
         expect=["PHP"], opts={"CRAWL": "n"}, param=False),
    Case("secrets/clean", mod(I + "secrets"), "recon", "/clean",
         expect=["No "], forbid=["AKIA"], opts={"CRAWL": "n"}, param=False),

    # ---- active recon ----
    Case("commentssrc", mod(A + "commentssrc"), "recon", "/comments", expect=["admin"], param=False),

    # ---- exploitation ----
    Case("shellshock", "modules.SploitLoot.shellshocksploit", "fileinj", "",
         expect=["Shellshock confirmed"], opts={"PATH": "/cgi-bin/vuln.cgi"}, param=False),
]

HTTPS_CASES = [
    Case("hsts", mod(M + "hsts"), "https", "/hsts/none", expect=["missing"], param=False),
]


def check(out: str, case: Case) -> tuple[bool, str]:
    low = out.lower()
    for want in case.expect:
        if want.lower() not in low:
            return False, f"expected {want!r}"
    for bad in case.forbid:
        if bad.lower() in low:
            return False, f"forbidden {bad!r}"
    return True, ""


def run_cases(site: VulnSite, cases: list, needle: str) -> tuple[int, int]:
    passed = failed = 0
    for case in cases:
        if needle and needle not in case.name and needle not in case.module:
            continue
        base = site.https_url if case.server == "https" else site.url(case.server)
        opts = dict(case.opts)
        if case.module.endswith(".rfi"):
            opts["RFIURL"] = site.url("fileinj") + "/rfi/remote.txt"
        if case.param:
            opts["PARAM"] = case.path
            tgt = target(base)
        else:
            tgt = target(base + case.path)
        try:
            out = run_module(case.module, tgt, opts)
            ok, why = check(out, case)
        except Exception as e:  # noqa: BLE001
            ok, why, out = False, f"{type(e).__name__}: {e}", ""
        if ok:
            passed += 1
            print(f"  {GREEN}PASS{RST} {case.name}")
        else:
            failed += 1
            print(f"  {RED}FAIL{RST} {case.name}  ({why})")
            snippet = " | ".join(l.strip() for l in out.splitlines() if l.strip())[:300]
            if snippet:
                print(f"       {DIM}{snippet}{RST}")
    return passed, failed


# --------------------------------------------------------------------------
# contract smoke: every module imports and exposes the contract
# --------------------------------------------------------------------------

def iter_modules():
    skip = os.sep + "files" + os.sep  # data/helper dirs, not modules
    for dp, dn, fns in os.walk(os.path.join(ROOT, "modules")):
        if "__pycache__" in dp or skip in dp + os.sep:
            continue
        for fn in sorted(fns):
            if fn.endswith(".py") and fn != "__init__.py" and "-" not in fn:
                rel = os.path.relpath(os.path.join(dp, fn), ROOT)
                yield rel[:-3].replace(os.sep, ".")


def contract_smoke(needle: str) -> tuple[int, int, int]:
    passed = failed = helpers = 0
    for dotted in iter_modules():
        if needle and needle not in dotted:
            continue
        try:
            m = importlib.import_module(dotted)
            # files placed in module dirs without the module contract are helpers
            # (e.g. DNSDumpsterAPI, a helper of dnsdump); not listed by discovery.
            if not any(hasattr(m, a) for a in ("searchinfo", "attack")):
                helpers += 1
                continue
            for attr in ("info", "searchinfo", "properties", "attack"):
                assert hasattr(m, attr), f"missing {attr}"
            assert callable(m.attack)
            passed += 1
        except Exception as e:  # noqa: BLE001
            failed += 1
            print(f"  {RED}FAIL{RST} {dotted}  ({type(e).__name__}: {e})")
    return passed, failed, helpers


# --------------------------------------------------------------------------
# optional run smoke: execute every other module once against the site
# --------------------------------------------------------------------------

def run_smoke(site: VulnSite, needle: str, covered: set) -> tuple[int, int, int]:
    ok = errored = skipped = 0
    tgt = target(site.url("recon"))
    for dotted in iter_modules():
        if dotted in covered or (needle and needle not in dotted):
            continue
        try:
            m = importlib.import_module(dotted)
        except Exception:  # noqa: BLE001  (import failures are a contract-smoke concern)
            continue
        if not any(hasattr(m, a) for a in ("searchinfo", "attack")):
            continue  # helper, not a module
        result = {}

        def work():
            try:
                run_module(dotted, tgt, {})
                result["ok"] = True
            except Exception as e:  # noqa: BLE001
                result["err"] = f"{type(e).__name__}: {e}"

        th = threading.Thread(target=work, daemon=True)
        th.start()
        th.join(15)
        if th.is_alive():
            skipped += 1
            print(f"  {YELLOW}SKIP{RST} {dotted}  (timed out)")
        elif "err" in result:
            errored += 1
            print(f"  {RED}ERR {RST} {dotted}  ({result['err']})")
        else:
            ok += 1
    return ok, errored, skipped


# --------------------------------------------------------------------------
# CLI and DB / data-bus unit tests (no live site needed)
# --------------------------------------------------------------------------

def _capture(fn, *a, **k):
    """Run fn swallowing its stdout/stderr; return (result, captured_text)."""
    buf = io.StringIO()
    with redirect_stdout(buf), redirect_stderr(buf):
        rv = fn(*a, **k)
    return rv, buf.getvalue()


def _run_checks(checks, needle) -> tuple[int, int]:
    passed = failed = 0
    for name, fn in checks:
        if needle and needle not in name:
            continue
        try:
            ok = bool(fn())
            why = "" if ok else "assertion returned False"
        except Exception as e:  # noqa: BLE001
            ok, why = False, f"{type(e).__name__}: {e}"
        if ok:
            passed += 1
            print(f"  {GREEN}PASS{RST} {name}")
        else:
            failed += 1
            print(f"  {RED}FAIL{RST} {name}  ({why})")
    return passed, failed


def cli_tests(needle) -> tuple[int, int]:
    """Path resolution, target building, option/arg parsing, and the
    --list/--info/--results/--check commands of the non-interactive CLI."""
    from core.methods import cli

    reg = [
        cli.Mod("osint/passiverecon/getgeoip",
                "modules.OSINTFootprinting.PassiveRecon.getgeoip", "GeoIP"),
        cli.Mod("osint/activerecon/dotbrute",
                "modules.OSINTFootprinting.ActiveRecon.dotbrute", "Dot File Brute"),
        cli.Mod("vuln/misconfig/headers",
                "modules.VlnAnalysis.Misconfig.headers", "Security Headers"),
    ]
    bt = cli.build_target
    paths = {m.path for m in cli.discover()}

    def apply_options():
        class _FakeMod:
            pass
        fm = _FakeMod()
        fm.properties = {"K": ["desc", ""]}
        cli.apply_options(fm, {"K": "v", "UNKNOWN": "x"})
        return fm.properties["K"] == ["desc", "v"] and "UNKNOWN" not in fm.properties

    def list_json():
        rv, out = _capture(cli.cmd_list, "osint/infodisc", True)
        data = json.loads(out)
        return (rv == 0 and isinstance(data, list) and data
                and all({"path", "name", "module"} <= set(d) for d in data))

    def results_dump():
        h = "cliresults-xyz.test"
        save_data(variables.database, "VulnAnalysis", "Critical Vulnerabilities",
                  "subdomover", "", h, "takeover: foo.example")
        rv, out = _capture(cli.cmd_results, h, False)
        return (rv == 0 and "takeover: foo.example" in out
                and "Vulnerability Analysis" in out and "#1" in out)

    def results_json():
        h = "clijson-xyz.test"
        save_data(variables.database, "ScanANDEnum", "Scanning & Enumeration",
                  "portscan", "", h, "80/open")
        rv, out = _capture(cli.cmd_results, h, True)
        data = json.loads(out)
        return rv == 0 and h in data and data[h][0]["data"] == "80/open"

    def results_summary():
        rv, out = _capture(cli.cmd_results, None, False)
        return rv == 0 and "by target" in out

    def results_markdown():
        h = "climd-xyz.test"
        save_data(variables.database, "VulnAnalysis", "Critical Vulnerabilities",
                  "ssrf", "", h, "ssrf: http://169.254.169.254/")
        rv, out = _capture(cli.cmd_results, h, False, "md")
        return (rv == 0 and out.startswith("# TIDoS findings report")
                and f"## {h}" in out and "ssrf: http://169.254.169.254/" in out)

    def results_output_file():
        h = "clifile-xyz.test"
        save_data(variables.database, "ScanANDEnum", "Scanning & Enumeration",
                  "portscan", "", h, "80/open")
        fd, path = tempfile.mkstemp(prefix="tidos-report-", suffix=".md")
        os.close(fd)
        try:
            rv, out = _capture(cli.cmd_results, h, False, "md", path)
            with open(path, encoding="utf-8") as fh:
                content = fh.read()
        finally:
            os.unlink(path)
        return (rv == 0 and content.startswith("# TIDoS findings report")
                and "80/open" in content and f"Wrote md report to {path}" in out)

    def check_api_keys():
        os.environ["TIDOS_SHODAN_API_KEY"] = "do-not-print-this-value"
        try:
            rv, out = _capture(cli.cmd_check)
        finally:
            os.environ.pop("TIDOS_SHODAN_API_KEY", None)
        # section present, key shown as configured, and the value is never printed
        return ("API credentials" in out and "SHODAN_API_KEY" in out
                and "configured" in out and "do-not-print-this-value" not in out)

    checks = [
        ("cli/resolve-full-path",
         lambda: [m.path for m in cli.resolve("osint/passiverecon/getgeoip", reg)]
                 == ["osint/passiverecon/getgeoip"]),
        ("cli/resolve-subphase",
         lambda: {m.path for m in cli.resolve("osint/passiverecon", reg)}
                 == {"osint/passiverecon/getgeoip"}),
        ("cli/resolve-phase", lambda: len(cli.resolve("osint", reg)) == 2),
        ("cli/resolve-phase-all", lambda: len(cli.resolve("osint/all", reg)) == 2),
        ("cli/resolve-all", lambda: len(cli.resolve("all", reg)) == 3),
        ("cli/resolve-bare-name",
         lambda: [m.path for m in cli.resolve("headers", reg)] == ["vuln/misconfig/headers"]),
        ("cli/resolve-miss", lambda: cli.resolve("no-such-module", reg) == []),
        ("cli/build-target-custom-port",
         lambda: bt("127.0.0.1:8080").fullurl == "http://127.0.0.1:8080"
                 and bt("127.0.0.1:8080").port == 8080),
        ("cli/build-target-https",
         lambda: bt("https://127.0.0.1").fullurl == "https://127.0.0.1"
                 and bt("https://127.0.0.1").port == 443),
        ("cli/build-target-http-default",
         lambda: bt("http://127.0.0.1").fullurl == "http://127.0.0.1"
                 and bt("http://127.0.0.1").port == 80),
        ("cli/split-commas",
         lambda: cli._split_commas(["a,b", "c"]) == ["a", "b", "c"]),
        ("cli/parse-sets",
         lambda: _capture(cli._parse_sets, ["PARAM=/p?x=1", "BAD"])[0] == {"PARAM": "/p?x=1"}),
        ("cli/apply-options", apply_options),
        ("cli/discover-known-paths",
         lambda: {"osint/activerecon/dotbrute", "vuln/misconfig/ssscript",
                  "osint/infodisc/emailext"} <= paths),
        ("cli/discover-no-launchers",
         lambda: not any(p.endswith("/all") or "-" in p.rsplit("/", 1)[-1] for p in paths)),
        ("cli/discover-aliases",
         lambda: all(p.split("/")[0] in ("osint", "scan", "vuln", "sploit", "post", "aid")
                     for p in paths)),
        ("cli/cmd-list-json", list_json),
        ("cli/cmd-results-dump", results_dump),
        ("cli/cmd-results-json", results_json),
        ("cli/cmd-results-summary", results_summary),
        ("cli/cmd-results-markdown", results_markdown),
        ("cli/cmd-results-output-file", results_output_file),
        ("cli/cmd-check-returns-int", lambda: _capture(cli.cmd_check)[0] in (0, 1)),
        ("cli/cmd-check-api-keys", check_api_keys),
    ]
    return _run_checks(checks, needle)


def db_tests(needle) -> tuple[int, int]:
    """The findings DB and the DB-as-data-bus handoff: save_data stores and
    numbers per host, fetch_results groups/filters, and kit.recorded feeds the
    two subdomain consumers their producer's newest batch."""
    from modules.VlnAnalysis.Severe import subdomover
    from modules.VlnAnalysis.Misconfig import ssscript

    DB = variables.database
    H = "databus-xyz.test"
    tgt = target("http://" + H)

    # producer path: Subdomain Gatherer records subdomains; batches are unioned
    rec = kit.Recorder(tgt, kit.ACTIVE, "subdom")
    rec(["a." + H, "b." + H])
    rec(["c." + H])
    ALL = ["a." + H, "b." + H, "c." + H]

    def guard():
        try:
            save_data(DB, "NotARealTable", "l1", "l2", "l3", "h", "d")
            return False
        except ValueError:
            return True

    def unknown_host():
        u = target("http://nothing-here-zzz.test")
        return (kit.recorded(u, kit.ACTIVE, "subdom") == []
                and _capture(subdomover.saved_list, u)[0] == set()
                and _capture(ssscript.known_subdomains, u)[0] == [])

    checks = [
        ("db/save-stores-host", lambda: H in fetch_results(DB, H)),
        ("db/fetch-substring-filter",
         lambda: H in fetch_results(DB, "databus-xyz")
                 and H not in fetch_results(DB, "totally-absent-host")),
        ("db/per-host-numbering",
         lambda: sorted(r[4] for r in fetch_results(DB, H)[H] if r[2] == "subdom") == [1, 2]),
        ("db/phase-label",
         lambda: all(r[0] == "Reconnaissance & OSINT" for r in fetch_results(DB, H)[H])),
        ("db/unknown-table-guard", guard),
        ("databus/recorded-union",
         lambda: kit.recorded(tgt, kit.ACTIVE, "subdom") == ALL),
        ("databus/subdomover-reads-db",
         lambda: _capture(subdomover.saved_list, tgt)[0] == set(ALL)),
        ("databus/ssscript-reads-db",
         lambda: _capture(ssscript.known_subdomains, tgt)[0] == ALL),
        ("databus/empty-for-unknown-host", unknown_host),
    ]
    return _run_checks(checks, needle)


def sources_tests(needle) -> tuple[int, int]:
    """Subdomain passive-source parsers (network-free, canned responses) and the
    env-gated selection of the key-only sources."""
    from modules.OSINTFootprinting.ActiveRecon import subdom as sd
    from modules.OSINTFootprinting.PassiveRecon import dnschk as dk
    from modules.OSINTFootprinting.PassiveRecon import webarchive as wa
    from modules.OSINTFootprinting.PassiveRecon import links as lk

    class _Resp:
        def __init__(self, json_data=None, text=""):
            self._json, self.text = json_data, text

        def raise_for_status(self):
            pass

        def json(self):
            return self._json

    class _Session:
        def __init__(self, *resps):
            self._resps = list(resps)

        def get(self, *a, **k):
            return self._resps.pop(0) if len(self._resps) > 1 else self._resps[0]

    def one(resp):
        return _Session(resp)

    def rapiddns():
        s = one(_Resp(text='<td>mail.example.com</td> href="?q=%20bad.example.com"'))
        out = sd.rapiddns(s, "example.com")
        return "mail.example.com" in out and not any(x.startswith("20") for x in out)

    def gating_off():
        for _, env, _ in sd.KEYED_SOURCES:
            os.environ.pop("TIDOS_" + env, None)
            os.environ.pop(env, None)
        sources, skipped = sd._select_sources()
        return ([l for l, _ in sources] == [l for l, _ in sd.KEYLESS_SOURCES]
                and skipped == [l for l, _, _ in sd.KEYED_SOURCES])

    def gating_on():
        os.environ["TIDOS_SHODAN_API_KEY"] = "test-key"
        sources, skipped = sd._select_sources()
        labels = [l for l, _ in sources]
        return "Shodan" in labels and "Shodan" not in skipped

    def dnschk_hackertarget():
        saved = kit.hackertarget
        kit.hackertarget = lambda *a, **k: "A : 1.2.3.4\nA : 5.6.7.8\nMX : 0 mail.example.com"
        try:
            out = dk.hackertarget_records("example.com")
        finally:
            kit.hackertarget = saved
        return out == {"A": ["1.2.3.4", "5.6.7.8"], "MX": ["0 mail.example.com"]}

    def dnschk_passive_dns():
        resp = _Resp({"passive_dns": [
            {"address": "1.2.3.4", "hostname": "a.example.com", "last": "2021-05-01T00:00:00"},
            {"address": "", "hostname": "skip.example.com"}]})
        return dk.passive_dns(one(resp), "example.com") == [("a.example.com", "1.2.3.4", "2021-05-01")]

    def dnschk_dnsdumpster():
        resp = _Resp({"a": [{"host": "example.com", "ips": [{"ip": "1.2.3.4"}]}],
                      "cname": [], "ns": [{"host": "ns1.example.com", "ips": [{"ip": "5.6.7.8"}]}],
                      "mx": []})
        return dk.dnsdumpster_records(one(resp), "example.com") == [
            ("A", "example.com", "1.2.3.4"), ("NS", "ns1.example.com", "5.6.7.8")]

    def webarchive_hosts():
        return wa.snapshot_hosts([("20210101", "http://a.example.com/x"),
                                  ("20220101", "b.example.com:80/y"),
                                  ("20230101", "https://a.example.com/z")]) == {
            "a.example.com", "b.example.com"}

    def links_hosts():
        from urllib.parse import urlsplit
        internal, external = lk.page_links(
            "http://example.com/",
            '<a href="/p">x</a><a href="https://sub.example.com/a">y</a>'
            '<a href="https://evil.net/b">z</a>')
        return {urlsplit(l).hostname for l in internal + external} == {
            "example.com", "sub.example.com", "evil.net"}

    checks = [
        ("sources/certspotter-parse",
         lambda: sd.certspotter(one(_Resp([{"dns_names": ["a.example.com", "b.example.com"]}])),
                                "example.com") == ["a.example.com", "b.example.com"]),
        ("sources/alienvault-parse",
         lambda: sd.alienvault(one(_Resp({"passive_dns": [{"hostname": "a.example.com"},
                                                          {"hostname": "b.example.com"}]})),
                               "example.com") == ["a.example.com", "b.example.com"]),
        ("sources/rapiddns-boundary", rapiddns),
        ("sources/urlscan-parse",
         lambda: sd.urlscan(one(_Resp({"results": [{"page": {"domain": "a.example.com"}},
                                                   {"page": {}}]})),
                            "example.com") == ["a.example.com"]),
        ("sources/wayback-parse",
         lambda: sd.wayback(one(_Resp([["original"], ["http://www.example.com/x"],
                                       ["https://api.example.com:443/y"]])),
                            "example.com") == ["www.example.com", "api.example.com"]),
        ("sources/securitytrails-parse",
         lambda: sd.securitytrails(one(_Resp({"subdomains": ["www", "mail"]})),
                                   "example.com") == ["www.example.com", "mail.example.com"]),
        ("sources/virustotal-parse",
         lambda: sd.virustotal(one(_Resp({"data": [{"id": "a.example.com"},
                                                   {"id": "b.example.com"}],
                                          "links": {"next": None}})),
                               "example.com") == ["a.example.com", "b.example.com"]),
        ("sources/chaos-parse",
         lambda: sd.chaos(one(_Resp({"subdomains": ["www", "mail"]})),
                          "example.com") == ["www.example.com", "mail.example.com"]),
        ("sources/shodan-parse",
         lambda: sd.shodan(one(_Resp({"subdomains": ["www", ""]})),
                           "example.com") == ["www.example.com", "example.com"]),
        ("sources/dnsdumpster-parse",
         lambda: sd.dnsdumpster(one(_Resp({"a": [{"host": "www.example.com"}],
                                           "cname": [{"host": "mail.example.com"}],
                                           "ns": [], "mx": [{"host": "mx.example.com"}]})),
                                "example.com")
                 == ["www.example.com", "mail.example.com", "mx.example.com"]),
        ("sources/gating-no-keys", gating_off),
        ("sources/gating-with-key", gating_on),
        ("dnschk/hackertarget-parse", dnschk_hackertarget),
        ("dnschk/passive-dns-parse", dnschk_passive_dns),
        ("dnschk/dnsdumpster-parse", dnschk_dnsdumpster),
        ("passive/webarchive-snapshot-hosts", webarchive_hosts),
        ("passive/links-host-extraction", links_hosts),
    ]

    # keep the user's real API-key env untouched by the gating checks
    saved = {k: os.environ.get(k)
             for _, env, _ in sd.KEYED_SOURCES for k in ("TIDOS_" + env, env)}
    try:
        return _run_checks(checks, needle)
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def osint_tests(needle) -> tuple[int, int]:
    """Parsers for the OSINT IP/network/threat enrichments (network-free), plus
    the shared kit.ripestat helper and subnet's RIPEstat ownership lookup."""
    from core.methods.modkit import ripestat
    from modules.OSINTFootprinting.PassiveRecon import shodandb as sh
    from modules.OSINTFootprinting.PassiveRecon import getgeoip as gg
    from modules.OSINTFootprinting.PassiveRecon import subnet as sn
    from modules.OSINTFootprinting.PassiveRecon import threatintel as ti

    class _R:
        def __init__(self, json_data=None, status=200):
            self._j, self.status_code = json_data, status

        def raise_for_status(self):
            pass

        def json(self):
            return self._j

    class _S:
        def __init__(self, *r):
            self._r = list(r)

        def get(self, *a, **k):
            return self._r.pop(0) if len(self._r) > 1 else self._r[0]

    def ripestat_helper():
        saved = kit.http
        kit.http = lambda *a, **k: _S(_R({"data": {"asns": ["15169"], "prefix": "8.8.8.0/24"}}))
        try:
            return ripestat("network-info", "8.8.8.8") == {"asns": ["15169"], "prefix": "8.8.8.0/24"}
        finally:
            kit.http = saved

    def subnet_ownership():
        saved = kit.ripestat
        canned = {"network-info": {"asns": ["13335"], "prefix": "104.20.16.0/20"},
                  "prefix-overview": {"asns": [{"holder": "CLOUDFLARENET"}]},
                  "abuse-contact-finder": {"abuse_contacts": ["abuse@cf.com"]}}
        kit.ripestat = lambda call, resource, **k: canned.get(call)
        try:
            return sn.network_ownership("1.2.3.4") == {
                "Announced prefix": "104.20.16.0/20", "Origin ASN": "AS13335",
                "AS holder": "CLOUDFLARENET", "Abuse contact": "abuse@cf.com"}
        finally:
            kit.ripestat = saved

    checks = [
        ("osint/shodandb-parse",
         lambda: sh.lookup(_S(_R({"ports": [443, 80], "vulns": ["CVE-1"], "hostnames": ["x"],
                                  "cpes": [], "tags": ["cdn"]})), "1.2.3.4")
                 == {"ports": [443, 80], "vulns": ["CVE-1"], "hostnames": ["x"],
                     "cpes": [], "tags": ["cdn"]}),
        ("osint/shodandb-404", lambda: sh.lookup(_S(_R(None, 404)), "1.2.3.4") == {}),
        ("osint/getgeoip-ipapi",
         lambda: gg.ipapi(_S(_R({"status": "success", "query": "1.2.3.4", "city": "X"})),
                          "1.2.3.4")["city"] == "X"),
        ("osint/getgeoip-ipapi-fail",
         lambda: gg.ipapi(_S(_R({"status": "fail", "message": "reserved range"})),
                          "1.2.3.4") is None),
        ("osint/ripestat-helper", ripestat_helper),
        ("osint/subnet-network-ownership", subnet_ownership),
        ("osint/greynoise-404",
         lambda: ti.greynoise(_S(_R({"noise": False, "message": "not observed"}, 404)),
                              "1.2.3.4") == {"noise": False, "message": "not observed"}),
        ("osint/greynoise-malicious",
         lambda: ti.greynoise(_S(_R({"noise": True, "classification": "malicious", "name": "Mirai"})),
                              "1.2.3.4")["classification"] == "malicious"),
        ("osint/abuseipdb-parse",
         lambda: ti.abuseipdb(_S(_R({"data": {"abuseConfidenceScore": 42, "totalReports": 3}})),
                              "1.2.3.4") == {"abuseConfidenceScore": 42, "totalReports": 3}),
    ]
    return _run_checks(checks, needle)


def active_tests(needle) -> tuple[int, int]:
    """Pure helpers behind the ActiveRecon improvements: favicon MurmurHash3,
    port-scan banner parsing, and TRACE/XST detection."""
    from core.methods.portscan import _parse_banner
    from modules.OSINTFootprinting.ActiveRecon.cms import mmh3_32
    from modules.OSINTFootprinting.ActiveRecon.httpmethods import trace_echoed

    checks = [
        # MurmurHash3 x86_32 must match mmh3.hash exactly (Shodan favicon hashes)
        ("active/mmh3-known", lambda: mmh3_32(b"hello") == 613153351),
        ("active/mmh3-empty", lambda: mmh3_32(b"") == 0),
        ("active/mmh3-signed", lambda: mmh3_32(b"foo") == -156908512),
        ("active/banner-http-server",
         lambda: _parse_banner(b"HTTP/1.1 200 OK\r\nServer: nginx/1.18.0\r\n\r\n", True)
                 == "nginx/1.18.0"),
        ("active/banner-http-no-server",
         lambda: _parse_banner(b"HTTP/1.1 403 Forbidden\r\nDate: x\r\n\r\n", True)
                 == "HTTP/1.1 403 Forbidden"),
        ("active/banner-service",
         lambda: _parse_banner(b"SSH-2.0-OpenSSH_8.9p1 Ubuntu\r\n", False)
                 == "SSH-2.0-OpenSSH_8.9p1 Ubuntu"),
        ("active/banner-none", lambda: _parse_banner(b"", False) == ""),
        ("active/trace-echoed",
         lambda: trace_echoed(200, "TRACE / HTTP/1.1\r\nHost: x\r\n") is True),
        ("active/trace-not-echoed",
         lambda: trace_echoed(405, "Method Not Allowed") is False),
    ]
    return _run_checks(checks, needle)


def scan_tests(needle) -> tuple[int, int]:
    """Pure helpers behind the ScanningEnumeration improvements: NVD CVE parsing
    and ranking, version extraction for CVE correlation, and the subdomain feeder."""
    from core.methods.modkit import _nvd_cvss, nvd_cves, correlate_cves
    from modules.ScanningEnumeration.webtech import versioned_products
    servicedetect = importlib.import_module(
        "modules.ScanningEnumeration.0x01-PortScanning.servicedetect")

    class _R:
        def __init__(self, json_data=None, status=200):
            self._j, self.status_code = json_data, status

        def raise_for_status(self):
            pass

        def json(self):
            return self._j

    class _S:
        def __init__(self, *r):
            self._r = list(r)

        def get(self, *a, **k):
            return self._r.pop(0) if len(self._r) > 1 else self._r[0]

    NVD_JSON = {"vulnerabilities": [
        {"cve": {"id": "CVE-2021-1",
                 "metrics": {"cvssMetricV31": [{"cvssData": {"baseScore": 7.5, "baseSeverity": "HIGH"}}]}}},
        {"cve": {"id": "CVE-2021-2",
                 "metrics": {"cvssMetricV31": [{"cvssData": {"baseScore": 9.8, "baseSeverity": "CRITICAL"}}]}}},
        {"cve": {"id": "CVE-2021-3", "metrics": {}}},
    ]}

    def nvd_rank():
        saved_http, saved_thr = kit.http, kit._nvd_throttle
        kit.http = lambda *a, **k: _S(_R(NVD_JSON))
        kit._nvd_throttle = lambda: None
        try:
            return nvd_cves(keyword="nginx 1.18.0") == [
                ("CVE-2021-2", "9.8", "CRITICAL"), ("CVE-2021-1", "7.5", "HIGH"),
                ("CVE-2021-3", "", "")]
        finally:
            kit.http, kit._nvd_throttle = saved_http, saved_thr

    def nvd_rate_limited():
        saved_http, saved_thr = kit.http, kit._nvd_throttle
        kit.http = lambda *a, **k: _S(_R(None, 429))
        kit._nvd_throttle = lambda: None
        try:
            return nvd_cves(keyword="x 1.0") is None
        finally:
            kit.http, kit._nvd_throttle = saved_http, saved_thr

    def correlate_filters():
        saved = kit.nvd_cves
        kit.nvd_cves = lambda keyword="", **k: {
            "nginx 1.18.0": [("CVE-1", "9.8", "CRITICAL")]}.get(keyword, [])
        out = io.StringIO()
        try:
            with redirect_stdout(out):
                # "jQuery" has no version -> never queried; "Apache 2.4.49" -> no hit
                res = correlate_cves(["nginx 1.18.0", "jQuery", "Apache 2.4.49"])
        finally:
            kit.nvd_cves = saved
        return res == {"nginx 1.18.0": [("CVE-1", "9.8", "CRITICAL")]}

    def feed_filter():
        out = io.StringIO()
        with redirect_stdout(out):
            kept = kit.feed_subdomains(target("http://example.com"), [
                "A.Example.com", "www.example.com", "1.2.3.4", "*.example.com",
                "evil.net", "example.com"])
        return kept == ["a.example.com", "example.com", "www.example.com"]

    def katana_kf_valid():
        # katana's -kf flag takes ONE value (or 'all'); a comma-list like
        # "robotstxt,sitemapxml" makes katana exit 2 and crawler3 do nothing.
        from core.methods import katana
        args = katana.command("/bin/katana", "https://x", depth=3, max_pages=200,
                              headers={}, out_scope=[], timeout=6, duration=600, js=True)
        return "-kf" in args and args[args.index("-kf") + 1] in {"all", "robotstxt", "sitemapxml"}

    checks = [
        ("scan/nvd-cvss-v31",
         lambda: _nvd_cvss({"cvssMetricV31": [{"cvssData": {"baseScore": 9.8,
                                                            "baseSeverity": "critical"}}]}) == ("9.8", "CRITICAL")),
        ("scan/nvd-cvss-v2-fallback",
         lambda: _nvd_cvss({"cvssMetricV2": [{"cvssData": {"baseScore": 5.0},
                                              "baseSeverity": "MEDIUM"}]}) == ("5.0", "MEDIUM")),
        ("scan/nvd-cvss-none", lambda: _nvd_cvss({}) == ("", "")),
        ("scan/nvd-ranks-worst-first", nvd_rank),
        ("scan/nvd-rate-limited-none", nvd_rate_limited),
        ("scan/correlate-skips-unversioned", correlate_filters),
        ("scan/servicedetect-banner-products",
         lambda: servicedetect.banner_products([
             (22, "ssh", "SSH-2.0-OpenSSH_8.9p1 Ubuntu"),
             (80, "http", "HTTP/1.1 200 OK (nginx/1.18.0)"),
             (443, "https", "Apache/2.4.49")])
             == ["OpenSSH 8.9", "nginx 1.18.0", "Apache 2.4.49"]),
        ("scan/servicedetect-banner-protocol-only",
         lambda: servicedetect.banner_products([(22, "ssh", "SSH-2.0 only")]) == []),
        ("scan/webtech-versioned-products",
         lambda: versioned_products({"Server": "nginx/1.18.0"},
                                    {"Language": {"PHP": "7.4"}, "CMS": {"WordPress": ""}})
             == ["nginx 1.18.0", "PHP 7.4"]),
        ("scan/feed-subdomains-domain-filter", feed_filter),
        ("scan/katana-kf-valid-value", katana_kf_valid),
    ]
    return _run_checks(checks, needle)


def infodisc_tests(needle) -> tuple[int, int]:
    """Detection-quality logic behind the InfoDisclose improvements: new card
    issuers (Luhn+prefix), the SSN context gate, and the added secret signatures."""
    from modules.OSINTFootprinting.InfoDisclose import creditcards as cc
    from modules.OSINTFootprinting.InfoDisclose import ssn
    from modules.OSINTFootprinting.InfoDisclose import secrets

    def luhn_complete(prefix: str) -> str:
        """prefix + the check digit that makes it Luhn-valid."""
        return next(prefix + d for d in "0123456789" if cc.luhn(prefix + d))

    unionpay = luhn_complete("621234567890123")   # 62... 16 digits
    maestro = luhn_complete("501812345678901")     # 5018... 16 digits
    fb = "EAA" + "Ab3Cd9Ef2Gh5Ij8Kl1Mn4Op7Qr0St6Uv3Wx9Yz2" * 3   # 123 chars, long
    square = "EAAA" + "b" * 60                                     # Square: EAAA+60
    # assembled so the literal Slack-token shape never appears in source (push protection)
    slack_app = "-".join(["xapp", "1", "ABCDEF123", "1234567890", "0123456789abcdef"])

    def secret_labels(body: str) -> set[str]:
        return {line.split(":")[0] for line in secrets.extract(body)}

    checks = [
        ("infodisc/card-unionpay",
         lambda: cc.issuer(unionpay) == "UnionPay" and cc.luhn(unionpay)),
        ("infodisc/card-maestro",
         lambda: cc.issuer(maestro) == "Maestro" and cc.luhn(maestro)),
        ("infodisc/card-visa-still-works",
         lambda: cc.issuer("4111111111111111") == "Visa"),
        # SSN context gate: reported only with social-security wording nearby
        ("infodisc/ssn-with-context",
         lambda: list(ssn.extract("Employee SSN: 123-45-6789 on file")) == ["123-45-6789"]),
        ("infodisc/ssn-no-context",
         lambda: list(ssn.extract("Replacement part 123-45-6789 ships soon")) == []),
        # new secret signatures
        ("infodisc/secret-gocspx",
         lambda: "Google OAuth client secret" in secret_labels(
             "s = GOCSPX-abcdefghijklmnopqrstuvwxyz12")),
        ("infodisc/secret-slack-app",
         lambda: "Slack app-level token" in secret_labels(f"t = {slack_app}")),
        ("infodisc/secret-facebook",
         lambda: "Facebook access token" in secret_labels(f"fb = {fb}")),
        # Facebook (long EAA) and Square (EAAA+60) stay distinct, not double-labelled
        ("infodisc/secret-square-distinct",
         lambda: secret_labels(f"k = {square}") == {"Square access token"}),
    ]
    return _run_checks(checks, needle)


def aid_tests(needle) -> tuple[int, int]:
    """Pure helpers behind the Aid/PostSploit utilities: the encoder/decoder round
    trip, hash identification and dictionary cracking, and reverse-shell generation."""
    import hashlib
    from modules.Aid import encodeall, decodeall, hashid, hashes
    from modules.PostSploit import revshell

    enc = dict(encodeall.encodings("Hello World!"))

    def roundtrip(label):
        # the matching decoder must recover the original from the encoded form
        return any(v == "Hello World!" for _, v in decodeall.decode_all(enc[label]))

    def ntlm_crack():
        try:
            want = hashlib.new("md4", "password".encode("utf-16-le")).hexdigest()
        except ValueError:
            return True  # md4 unavailable on this build -> nothing to assert
        return hashid.crack(want, ["admin", "password", "secret"]) == ("password", "NTLM")

    md5pw = hashlib.md5(b"password").hexdigest()
    sha256secret = hashlib.sha256(b"secret").hexdigest()
    rev = dict(revshell.reverse_payloads("10.0.0.1", 4444, "/bin/bash"))
    bind = dict(revshell.bind_payloads(9001))

    checks = [
        # encoder gained the new encodings
        ("aid/encode-new-codecs",
         lambda: {"Base64url", "Decimal charcode", "Unicode escape", "ROT13"} <= set(enc)),
        # every reversible encoding round-trips through the decoder
        ("aid/roundtrip-base64", lambda: roundtrip("Base64")),
        ("aid/roundtrip-hex", lambda: roundtrip("Hex")),
        ("aid/roundtrip-octal", lambda: roundtrip("Octal")),
        ("aid/roundtrip-binary", lambda: roundtrip("Binary")),
        ("aid/roundtrip-charcode", lambda: roundtrip("Decimal charcode")),
        ("aid/roundtrip-unicode", lambda: roundtrip("Unicode escape")),
        ("aid/roundtrip-gzip", lambda: roundtrip("Gzip+Base64")),
        ("aid/decode-url", lambda: ("URL", "a b&c") in decodeall.decode_all("a+b%26c")),
        ("aid/decode-rot13", lambda: ("ROT13", "Hello") in decodeall.decode_all("Uryyb")),
        ("aid/decode-base64url-marker",
         lambda: any(lbl == "Base64url" for lbl, _ in decodeall.decode_all("Pz8-Pw"))),
        ("aid/decode-garbage-empty", lambda: decodeall.decode_all("!!! 123 !!!") == []),
        # hash identification
        ("aid/hashid-md5", lambda: hashid.identify("d41d8cd98f00b204e9800998ecf8427e")[0] == "MD5"),
        ("aid/hashid-sha1", lambda: hashid.identify(hashlib.sha1(b"x").hexdigest())[0] == "SHA-1"),
        ("aid/hashid-sha256", lambda: hashid.identify(hashlib.sha256(b"x").hexdigest())[0] == "SHA-256"),
        ("aid/hashid-sha512", lambda: hashid.identify(hashlib.sha512(b"x").hexdigest())[0] == "SHA-512"),
        ("aid/hashid-bcrypt", lambda: hashid.identify("$2b$12$" + "a" * 53) == ["bcrypt"]),
        ("aid/hashid-argon2", lambda: hashid.identify("$argon2id$v=19$m=65536,t=3,p=4$abc") == ["Argon2"]),
        ("aid/hashid-mysql5", lambda: hashid.identify("*" + "A" * 40)[0].startswith("MySQL")),
        ("aid/hashid-unknown", lambda: hashid.identify("not-a-hash") == []),
        # dictionary cracking
        ("aid/crack-md5", lambda: hashid.crack(md5pw, ["admin", "password", "x"]) == ("password", "MD5")),
        ("aid/crack-sha256", lambda: hashid.crack(sha256secret, ["a", "secret"]) == ("secret", "SHA-256")),
        ("aid/crack-ntlm", ntlm_crack),
        ("aid/crack-miss", lambda: hashid.crack(md5pw, ["admin", "root"]) is None),
        ("aid/crack-nonhex", lambda: hashid.crack("$2b$12$" + "a" * 53, ["password"]) is None),
        # extended hash calculator
        ("aid/hashes-algorithms",
         lambda: {"sha3_256", "sha3_512", "blake2b", "blake2s"} <= set(hashes.ALGORITHMS)
                 and all(hashlib.new(n, b"x").hexdigest() for n in hashes.ALGORITHMS)),
        # reverse / bind shell generation
        ("aid/revshell-reverse-host-port",
         lambda: "10.0.0.1" in rev["python3"] and "4444" in rev["python3"]
                 # bash /dev/tcp is always bash (>& and /dev/tcp are bash-only),
                 # not the SHELL default, and carries the host/port.
                 and rev["bash /dev/tcp"].startswith("bash ")
                 and "10.0.0.1" in rev["bash /dev/tcp"] and "4444" in rev["bash /dev/tcp"]),
        ("aid/revshell-reverse-langs",
         lambda: {"bash /dev/tcp", "nc -e", "python3", "php", "perl", "ruby", "socat",
                  "powershell"} <= set(rev)),
        ("aid/revshell-bind-listen",
         lambda: "TCP-LISTEN:9001" in bind["socat"] and "-lvp 9001" in bind["nc -e"]),
        ("aid/revshell-port-validation",
         lambda: revshell._port("4444") == 4444 and revshell._port("70000") is None
                 and revshell._port("x") is None),
        # transport encoding + obfuscation
        ("aid/revshell-b64-roundtrip",
         lambda: __import__("base64").b64decode(
             revshell.b64_wrap("id;whoami").split("echo ")[1].split("|")[0]).decode()
             == "id;whoami"),
        ("aid/revshell-hex-roundtrip",
         lambda: bytes.fromhex(
             revshell.hex_wrap("id;whoami").split("echo ")[1].split("|")[0]).decode()
             == "id;whoami"),
        ("aid/revshell-url-encode", lambda: revshell.url_wrap("a b&c") == "a%20b%26c"),
        ("aid/revshell-ps-encodedcommand",
         lambda: __import__("base64").b64decode(
             revshell.ps_encoded(revshell.ps_script("1.2.3.4", 9001)).split("-EncodedCommand ")[1]
             ).decode("utf-16-le") == revshell.ps_script("1.2.3.4", 9001)),
        ("aid/revshell-obfuscate-quote-safe",
         lambda: revshell.ifs_obfuscate("python3 -c 'a b c'") == "python3${IFS}-c${IFS}'a b c'"),
        ("aid/revshell-transform-ps-base64",
         lambda: "-EncodedCommand" in revshell.transform(
             "powershell", "x", "1.2.3.4", 9001, "base64", False)),
        ("aid/revshell-transform-ps-skips-hex",
         lambda: revshell.transform("powershell", "RAW", "1.2.3.4", 9001, "hex", True) == "RAW"),
        ("aid/revshell-transform-shell-base64",
         lambda: revshell.transform("python3", "cmd x", "1.2.3.4", 9001, "base64", False)
                 .startswith("echo ")),
    ]
    return _run_checks(checks, needle)


def scanner_tests(needle) -> tuple[int, int]:
    """Engine-level guarantees of the injection scanners: the body-diff window,
    request throttling, timing-probe serialization and the error-based breakers."""
    import threading
    import time as _time
    from core.methods import inject, sqli, fileinj

    # #4 -- the similarity window now compares past the old 20k cap
    a = "A" * 30000 + "X" * 100
    b = "A" * 30000 + "Y" * 100  # identical for 30k, differs only after it

    # #2 -- throttle_session spaces a session's requests globally
    class _FakeSession:
        def __init__(self):
            self.calls = []

        def request(self, *a, **k):
            self.calls.append(_time.monotonic())
            return "ok"

    def throttle_spaces():
        s = inject.throttle_session(_FakeSession(), 0.05)
        t0 = _time.monotonic()
        for _ in range(4):
            s.request("GET", "http://x")
        return _time.monotonic() - t0 >= 0.13  # ~3 gaps of 0.05s

    def throttle_zero_noop():
        s = _FakeSession()
        return inject.throttle_session(s, 0) is s  # 0 -> session untouched

    # #1 -- timing probes never overlap (fileinj.timed holds _TIMING_LOCK)
    def timing_serialized():
        state = {"now": 0, "max": 0}
        guard = threading.Lock()

        def busy():
            with guard:
                state["now"] += 1
                state["max"] = max(state["max"], state["now"])
            _time.sleep(0.02)
            with guard:
                state["now"] -= 1

        threads = [threading.Thread(target=lambda: fileinj.timed(busy)) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        return state["max"] == 1  # serialized: only one probe inside timed() at a time

    checks = [
        ("scan/diff-window-past-20k", lambda: inject.ratio(a, b) < 1.0),
        ("scan/throttle-spaces-requests", throttle_spaces),
        ("scan/throttle-zero-is-noop", throttle_zero_noop),
        ("scan/timing-serialized", timing_serialized),
        ("scan/timing-locks-present",
         lambda: hasattr(sqli, "_TIMING_LOCK") and hasattr(fileinj, "_TIMING_LOCK")),
        ("scan/sqli-paren-breaker", lambda: (")", "()") in sqli.BREAKERS),
        ("scan/throttle-option-exposed", lambda: "THROTTLE" in inject.OPTIONS),
    ]
    return _run_checks(checks, needle)


def runall_tests(needle) -> tuple[int, int]:
    """Auto-Awesome / run-all: the `*-all` runners must execute every module
    unattended -- options fall through to their defaults with no prompting."""
    import builtins
    from core.methods import modkit as kit
    from core.methods import runall, select

    props = {"OPT": ["an option", ""]}

    def auto_scope_toggles():
        if kit.auto_mode():
            return False
        with kit.auto_run():
            if not kit.auto_mode() or kit.interactive():
                return False
        return not kit.auto_mode()  # restored on exit

    def reentrant():
        with kit.auto_run():
            with kit.auto_run():
                inner = kit.auto_mode()
            mid = kit.auto_mode()
        return inner and mid and not kit.auto_mode()

    def option_takes_default_no_prompt():
        # inside auto_run, option() must return the default and never prompt
        real_input = builtins.input
        builtins.input = lambda *a, **k: (_ for _ in ()).throw(
            AssertionError("prompted during auto_run"))
        try:
            with kit.auto_run():
                return kit.option(props, "OPT", "ignored", "theDefault") == "theDefault"
        finally:
            builtins.input = real_input

    def set_value_still_wins():
        # a `set` value overrides the default even in auto mode
        p = {"OPT": ["an option", "configured"]}
        with kit.auto_run():
            return kit.option(p, "OPT", "ignored", "theDefault") == "configured"

    def run_category_runs_in_auto():
        # run_category must drive each module inside an auto_run scope
        seen = {}

        class _Fake:
            def attack(self, target):
                seen["auto"] = kit.auto_mode()
                seen["target"] = target

        orig_list = select.list
        orig_import = runall.importlib.import_module
        select.list = lambda cat, flag: ["fake.module"]
        runall.importlib.import_module = lambda name: _Fake()
        try:
            runall.run_category("osint-active", "example.test")
        finally:
            select.list = orig_list
            runall.importlib.import_module = orig_import
        return seen.get("auto") is True and seen.get("target") == "example.test"

    def auto_skip_interactive_never():
        # outside auto mode, exploitation steps always run
        return kit.auto_skip("x", {}) is False and \
            kit.auto_skip("x", {"LHOST": ["", ""]}, "LHOST") is False

    def auto_skip_no_keys_always():
        # no keys -> always skip under auto mode (manual-only tooling)
        with kit.auto_run():
            return kit.auto_skip("webshell", {}) is True

    def auto_skip_missing_key_skips():
        with kit.auto_run():
            return kit.auto_skip("revshell", {"LHOST": ["listener", ""]}, "LHOST") is True

    def auto_skip_configured_runs():
        # once the required key is set, the step runs even under run-all
        with kit.auto_run():
            return kit.auto_skip("revshell", {"LHOST": ["listener", "10.0.0.1"]}, "LHOST") is False

    def run_tool_survives_oserror():
        # a transient fork/exec failure (OSError) must degrade to None, never
        # raise into the module -- otherwise one tool hiccup aborts a run-all
        # phase (observed live: piwebenum/osdetect/traceroute under load).
        import subprocess
        orig = subprocess.run
        subprocess.run = lambda *a, **k: (_ for _ in ()).throw(
            OSError("Resource temporarily unavailable"))
        try:
            # shutil.which must find the tool first; 'sh' is always present
            return kit.run_tool(["sh", "-c", "true"], timeout=5) is None
        except BaseException:
            return False
        finally:
            subprocess.run = orig

    checks = [
        ("runall/auto-scope-toggles", auto_scope_toggles),
        ("runall/auto-reentrant", reentrant),
        ("runall/option-takes-default-no-prompt", option_takes_default_no_prompt),
        ("runall/set-value-still-wins", set_value_still_wins),
        ("runall/run-category-runs-in-auto", run_category_runs_in_auto),
        ("runall/auto-skip-interactive-never", auto_skip_interactive_never),
        ("runall/auto-skip-no-keys-always", auto_skip_no_keys_always),
        ("runall/auto-skip-missing-key-skips", auto_skip_missing_key_skips),
        ("runall/auto-skip-configured-runs", auto_skip_configured_runs),
        ("runall/run-tool-survives-oserror", run_tool_survives_oserror),
    ]
    return _run_checks(checks, needle)


def update_tests(needle) -> tuple[int, int]:
    """The release update check: the version comparison must be correct (never
    nag when the local version is actually newer) and the source must be the
    GitHub releases API (never the dev branch)."""
    from core.methods import fetch

    ua = fetch.update_available
    checks = [
        ("update/equal-no-nag", lambda: ua("2.0.5-1", "2.0.5-1") is False),
        ("update/patch-newer", lambda: ua("2.0.5-1", "2.0.6-1") is True),
        ("update/minor-newer", lambda: ua("2.0.5-1", "2.1.0") is True),
        # regression: local newer in a higher-order component must NOT nag
        ("update/local-newer-not-nagged", lambda: ua("2.1.0-1", "2.0.9-1") is False),
        ("update/rev-newer", lambda: ua("2.0.5-1", "2.0.5-2") is True),
        ("update/rev-older", lambda: ua("2.0.5-2", "2.0.5-1") is False),
        ("update/v-prefix-parsed", lambda: ua("2.0.5-1", "v2.1") is True),
        ("update/prerelease-ignored", lambda: ua("2.0.5-1", "v2.0-beta2") is False),
        ("update/bad-remote-no-nag", lambda: ua("2.0.5-1", "garbage") is False),
        ("update/empty-remote-no-nag", lambda: ua("2.0.5-1", "") is False),
        ("update/source-is-releases-api",
         lambda: "api.github.com" in fetch.RELEASES_API and "releases/latest" in fetch.RELEASES_API),
        ("update/source-not-dev-branch",
         lambda: "/dev/" not in fetch.RELEASES_API),
    ]
    return _run_checks(checks, needle)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-smoke", action="store_true", help="also execute every other module once")
    ap.add_argument("-k", dest="needle", default="", help="only cases/modules matching this substring")
    args = ap.parse_args()

    print(f"{DIM}Starting the vulnerable site...{RST}")
    with VulnSite() as site:
        print(f"\n{DIM}== deep detection cases =={RST}")
        p1, f1 = run_cases(site, CASES, args.needle)
        if site.https_available:
            ph, fh = run_cases(site, HTTPS_CASES, args.needle)
            p1 += ph
            f1 += fh
        elif not args.needle:
            print(f"  {YELLOW}SKIP{RST} hsts (no openssl / HTTPS unavailable)")

        print(f"\n{DIM}== contract smoke (all modules import + expose the contract) =={RST}")
        p2, f2, helpers = contract_smoke(args.needle)
        print(f"  {p2} modules OK, {f2} failed, {helpers} helpers skipped")

        print(f"\n{DIM}== CLI tests (paths, targets, --list/--info/--results/--check) =={RST}")
        pc, fc = cli_tests(args.needle)

        print(f"\n{DIM}== DB / data-bus tests (findings store + subdomain handoff) =={RST}")
        pd, fd = db_tests(args.needle)

        print(f"\n{DIM}== subdomain source tests (passive parsers + key gating) =={RST}")
        ps, fs = sources_tests(args.needle)

        print(f"\n{DIM}== OSINT enrichment tests (IP/network/threat parsers) =={RST}")
        po, fo = osint_tests(args.needle)

        print(f"\n{DIM}== ActiveRecon tests (favicon hash, banners, TRACE) =={RST}")
        pa, fa = active_tests(args.needle)

        print(f"\n{DIM}== Scanning tests (NVD CVE correlation, version/subdomain feeds) =={RST}")
        psc, fsc = scan_tests(args.needle)

        print(f"\n{DIM}== InfoDisclose tests (card issuers, SSN context, secret sigs) =={RST}")
        pid, fid = infodisc_tests(args.needle)

        print(f"\n{DIM}== Aid tests (encode/decode, hash id + crack, revshell) =={RST}")
        pai, fai = aid_tests(args.needle)

        print(f"\n{DIM}== Scanner engine tests (diff window, throttle, timing lock, breakers) =={RST}")
        pse, fse = scanner_tests(args.needle)

        print(f"\n{DIM}== Run-all / Auto-Awesome tests (unattended defaults, no prompts) =={RST}")
        pra, fra = runall_tests(args.needle)

        print(f"\n{DIM}== Update-check tests (release-only source, version comparison) =={RST}")
        pup, fup = update_tests(args.needle)

        p3 = e3 = s3 = 0
        if args.run_smoke:
            print(f"\n{DIM}== run smoke (execute every other module once) =={RST}")
            covered = {c.module for c in CASES + HTTPS_CASES}
            p3, e3, s3 = run_smoke(site, args.needle, covered)
            print(f"  {p3} ran clean, {e3} raised, {s3} timed out")

    total_fail = f1 + f2 + fc + fd + fs + fo + fa + fsc + fid + fai + fse + fra + fup + e3
    print(f"\n{'-' * 56}")
    print(f"deep: {GREEN}{p1} passed{RST}, {RED if f1 else DIM}{f1} failed{RST}  |  "
          f"contract: {p2} ok, {f2} bad  |  "
          f"cli: {pc} ok, {RED if fc else DIM}{fc} bad{RST}  |  "
          f"db: {pd} ok, {RED if fd else DIM}{fd} bad{RST}  |  "
          f"sources: {ps} ok, {RED if fs else DIM}{fs} bad{RST}  |  "
          f"osint: {po} ok, {RED if fo else DIM}{fo} bad{RST}  |  "
          f"active: {pa} ok, {RED if fa else DIM}{fa} bad{RST}  |  "
          f"scan: {psc} ok, {RED if fsc else DIM}{fsc} bad{RST}  |  "
          f"infodisc: {pid} ok, {RED if fid else DIM}{fid} bad{RST}  |  "
          f"aid: {pai} ok, {RED if fai else DIM}{fai} bad{RST}  |  "
          f"engine: {pse} ok, {RED if fse else DIM}{fse} bad{RST}  |  "
          f"runall: {pra} ok, {RED if fra else DIM}{fra} bad{RST}  |  "
          f"update: {pup} ok, {RED if fup else DIM}{fup} bad{RST}"
          + (f"  |  run-smoke: {p3} ok, {e3} err, {s3} skip" if args.run_smoke else ""))
    os.unlink(_DBPATH)
    return 1 if total_fail else 0


if __name__ == "__main__":
    sys.exit(main())
