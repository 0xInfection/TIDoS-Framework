#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
#-:-:-:-:-:-:-:-:-:-:-:-:#
#    TIDoS Framework     #
#-:-:-:-:-:-:-:-:-:-:-:-:#

# This module requires TIDoS Framework
# https://github.com/0xInfection/TIDoS-Framework

"""
Shared building blocks for TIDoS modules.

Every module exposes the same contract to the console / CLI / GUI:

    info       -- long description (shown by `info`)
    searchinfo -- short name (shown by `list` / `find`)
    properties -- {"OPT": ["description", "value"]} (edited with `set`)
    attack(target)

This kit keeps the boring parts out of the modules themselves:

    * target helpers   -- host(), url(), domain(), resolve()
    * options          -- option() / flag(): use the `set` value, else prompt
                          interactively, else fall back to a default (CLI/VAL)
    * HTTP             -- http(): Tor-aware session with sane timeouts
    * output           -- info(), good(), bad(), warn(), found(), bullet()
    * persistence      -- Recorder: thin wrapper around save_data()
    * files            -- wordlist(), logdir()
    * externals        -- apikey(), run_tool(), command(), hackertarget()
"""

from __future__ import annotations

import base64
import functools
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from typing import Iterable
from urllib.parse import urlsplit

import urllib3
from requests.adapters import HTTPAdapter

from core.Core.colors import C, G, GR, O, R, color
from core.database.database_module import save_data, fetch_results
from core.methods.tor import session as _tor_session
from core.variables import database

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

DEFAULT_TIMEOUT = 10
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)

# (module, lvl1) pairs used by the results database. Keep these strings
# stable: the GUI and older databases key on them.
PASSIVE = ("ReconANDOSINT", "Passive Reconnaissance & OSINT")
ACTIVE = ("ReconANDOSINT", "Active Reconnaissance")
INFODISC = ("ReconANDOSINT", "Information Disclosure")
SCAN = ("ScanANDEnum", "Scanning & Enumeration")
PORTSCAN = ("ScanANDEnum", "Port Scanning")
CRAWL = ("ScanANDEnum", "Crawling")
MISCONFIG = ("VulnAnalysis", "Basic Bugs & Misconfigurations")
CRITICAL = ("VulnAnalysis", "Critical Vulnerabilities")
BRUTE = ("VulnAnalysis", "Brute Force Tools")


# --------------------------------------------------------------------------
# targets
# --------------------------------------------------------------------------

def as_url(target) -> str:
    """Full URL of a target (credentials included), without trailing slash.

    Accepts a core.methods.threat.Target or a plain string. Bare hosts/IPs
    get an http:// scheme so they can be requested directly.
    """
    raw = getattr(target, "fullurl", None) or str(target)
    raw = raw.strip()
    if "://" not in raw:
        raw = "http://" + raw
    return raw.rstrip("/")


def url(target) -> str:
    """Alias of as_url(); reads better at call sites: requests.get(url(t))."""
    return as_url(target)


def host(target) -> str:
    """Bare hostname (or IP) of a target: no scheme, credentials or port."""
    name = getattr(target, "name", "")
    if name:
        return name
    return urlsplit(as_url(target)).hostname or ""


def domain(target) -> str:
    """Registrable domain of the target (example.co.uk for a.b.example.co.uk)."""
    h = host(target)
    try:
        import tldextract
        ext = tldextract.extract(h)
        if ext.domain and ext.suffix:
            return f"{ext.domain}.{ext.suffix}"
    except Exception:
        pass
    return h


def resolve(target) -> str:
    """IPv4 address of the target ('' if it does not resolve)."""
    h = host(target)
    if is_ip(h):
        return h
    try:
        return socket.gethostbyname(h)
    except (OSError, UnicodeError):
        return getattr(target, "ip", "") or ""


def is_ip(value: str) -> bool:
    return bool(re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", value or ""))


# --------------------------------------------------------------------------
# options
# --------------------------------------------------------------------------

def is_root() -> bool:
    """True when running with root privileges (needed for raw-packet scans)."""
    return hasattr(os, "geteuid") and os.geteuid() == 0


_AUTO_DEPTH = 0


def auto_run():
    """Context manager: suppress every interactive prompt within its scope.

    Used by the `*-all` / Auto-Awesome runners so a whole category runs
    unattended -- each option() call falls straight through to its default
    instead of stopping to ask, even on a console TTY. Re-entrant.
    """
    import contextlib

    @contextlib.contextmanager
    def _scope():
        global _AUTO_DEPTH
        _AUTO_DEPTH += 1
        try:
            yield
        finally:
            _AUTO_DEPTH -= 1

    return _scope()


def auto_mode() -> bool:
    """True while an auto_run() scope is active (run-all / Auto-Awesome)."""
    return _AUTO_DEPTH > 0


def auto_skip(what: str, properties: dict | None = None, *keys: str) -> bool:
    """Guard exploitation steps against unattended run-all / Auto-Awesome.

    Returns True (and prints a notice) when a step should be skipped because
    we are running unattended and it has not been explicitly configured:

      * no `keys`  -- always skip in auto mode (manual-only tooling, e.g. a
                      webshell generator that drops a file on disk).
      * with `keys`-- skip only while one of those `set` options is still
                      blank (e.g. LHOST for a reverse shell); once every key
                      is configured the step is allowed to run.

    Interactive runs are never skipped (the operator asked for it on purpose).
    """
    if not auto_mode():
        return False
    missing = [k for k in keys if not setting(properties or {}, k)]
    if keys and not missing:
        return False  # fully configured -> let it run even under run-all
    detail = f" -- set {', '.join(missing)} to run it" if missing else ""
    warn(f"Auto-Awesome: skipping {what}{detail}.")
    return True


def interactive() -> bool:
    """True when we may prompt the user (console session on a TTY).

    Always False inside an auto_run() scope so the `*-all` runners never
    block on input and use each option's default instead.
    """
    if _AUTO_DEPTH > 0:
        return False
    try:
        return sys.stdin.isatty()
    except (AttributeError, ValueError):
        return False


def option(properties: dict, key: str, prompt: str, default: str = "") -> str:
    """Resolve a module option.

    1. value configured with `set KEY VAL` (or a VAL session file)
    2. interactive prompt (enter keeps the default)
    3. the default
    `none` is treated as an explicitly empty value.
    """
    value = ""
    if key in properties:
        value = str(properties[key][1]).strip()
    if value.lower() == "none":
        return ""
    if value:
        return value
    if interactive():
        hint = f" [{default}]" if default else ""
        try:
            answer = input(f"{O} [§] {prompt}{hint} :> {color.END}").strip()
        except EOFError:
            answer = ""
        return answer or default
    return default


def flag(properties: dict, key: str, prompt: str, default: bool = False) -> bool:
    """Boolean option: y/yes/true/1/on → True."""
    value = option(properties, key, prompt + " (y/n)", "y" if default else "n")
    return value.strip().lower() in ("y", "yes", "true", "1", "on")


def number(properties: dict, key: str, prompt: str, default: float) -> float:
    """Float option (timeouts, delays)."""
    value = option(properties, key, prompt, str(default))
    try:
        return float(value)
    except ValueError:
        warn(f"Invalid number '{value}' for {key}, using {default}.")
        return default


# Optional request extras shared by every module that talks HTTP to the target:
#     properties = {**kit.AUTH_OPTIONS, ...}
#     session = kit.http(headers=kit.request_headers(properties))
AUTH_OPTIONS = {
    "COOKIE": ["Cookie header sent with every request, e.g. 'PHPSESSID=abc; role=admin'", ""],
    "HEADERS": ["Extra request headers 'Name: value'; separate several with '||'", ""],
}


def setting(properties: dict, key: str, default: str = "") -> str:
    """A value configured with `set`, never prompted for (optional extras)."""
    value = str(properties[key][1]).strip() if key in properties else ""
    if value.lower() == "none":
        return ""
    return value or default


def parse_headers(spec: str) -> dict[str, str]:
    """'A: 1 || B: 2' (or one per line) -> {'A': '1', 'B': '2'}; bad entries are skipped."""
    headers: dict[str, str] = {}
    for item in re.split(r"\|\||[\r\n]+", spec):
        item = item.strip()
        if not item:
            continue
        name, sep, value = item.partition(":")
        name, value = name.strip(), value.strip()
        if not sep or not re.fullmatch(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+", name):
            warn(f"Ignoring malformed header '{item}' (expected 'Name: value').")
            continue
        headers[name] = value
    return headers


def request_headers(properties: dict) -> dict[str, str]:
    """Headers from the HEADERS and COOKIE options (COOKIE is merged into any Cookie header)."""
    headers = parse_headers(setting(properties, "HEADERS"))
    cookie = setting(properties, "COOKIE")
    if cookie:
        existing = {k.lower(): k for k in headers}.get("cookie")
        if existing:
            cookie = f"{headers.pop(existing)}; {cookie}"
        headers["Cookie"] = cookie
    return headers


def integer(properties: dict, key: str, prompt: str, default: int) -> int:
    value = option(properties, key, prompt, str(default))
    try:
        return int(value)
    except ValueError:
        warn(f"Invalid number '{value}' for {key}, using {default}.")
        return default


# --------------------------------------------------------------------------
# HTTP
# --------------------------------------------------------------------------

def http(timeout: float = DEFAULT_TIMEOUT, headers: dict | None = None):
    """A requests session that honours `tor on`, skips TLS verification
    (we're pentesting, self-signed certs are the norm) and never hangs."""
    s = _tor_session()
    s.verify = False
    s.headers["User-Agent"] = USER_AGENT
    if headers:
        s.headers.update(headers)
    # Size the connection pool for the threaded scanners (dirbrute/harvest fan a
    # single shared session out to as many as 32 workers); urllib3's default
    # pool_maxsize of 10 would otherwise discard and rebuild connections under
    # that concurrency, which can garble a response into a false negative.
    adapter = HTTPAdapter(pool_connections=32, pool_maxsize=32)
    s.mount("http://", adapter)
    s.mount("https://", adapter)
    # keyword passed at call time still wins over this default
    s.request = functools.partial(s.request, timeout=timeout)
    return s


# --------------------------------------------------------------------------
# output
# --------------------------------------------------------------------------

def info(msg: str) -> None:
    print(f"{GR} [*] {msg}{color.END}")


def good(msg: str) -> None:
    print(f"{G} [+] {msg}{C}{color.TR2}{color.END}")


def bad(msg: str) -> None:
    print(f"{R} [-] {msg}{color.END}")


def warn(msg: str) -> None:
    print(f"{O} [!] {msg}{color.END}")


def found(label: str, value) -> None:
    """`[+] Label :> value` in the framework's powerline style."""
    print(f"{O} [+] {label} :> {C}{color.TR3}{C}{G}{value}{C}{color.TR2}{color.END}")


def bullet(text, indent: int = 3) -> None:
    print(f"{C}{' ' * indent}- {text}{color.END}")


def kv_table(pairs: Iterable[tuple[str, object]], indent: int = 3) -> None:
    """Aligned key/value listing (skips empty values)."""
    pairs = [(str(k), str(v)) for k, v in pairs if v not in (None, "", [])]
    if not pairs:
        return
    width = max(len(k) for k, _ in pairs)
    for k, v in pairs:
        print(f"{' ' * indent}{O}{k.ljust(width)}{color.END} : {C}{v}{color.END}")


# --------------------------------------------------------------------------
# persistence
# --------------------------------------------------------------------------

def stored(lvl1: str, label: str, n: int) -> None:
    """A subtle one-line note of what just went into the results database, so a
    run is transparent about everything it persists (dim, [db]-tagged)."""
    print(f"\033[2m [db] saved {n} line{'' if n == 1 else 's'} "
          f"to the results DB: {lvl1} > {label}\033[0m")


class Recorder:
    """Store findings in the session database under a fixed module path.

        rec = Recorder(target, PASSIVE, "whois")
        rec("raw whois text")
    """

    def __init__(self, target, section: tuple[str, str], lvl2: str, lvl3: str = ""):
        self.module, self.lvl1 = section
        self.lvl2 = lvl2
        self.lvl3 = lvl3
        self.host = host(target)

    def __call__(self, data) -> None:
        if not isinstance(data, (str, bytes, dict)) and hasattr(data, "__iter__"):
            data = "\n".join(str(d) for d in data)  # lists, sets, generators...
        text = str(data)
        try:
            save_data(database, self.module, self.lvl1, self.lvl2, self.lvl3, self.host, text)
        except Exception as e:  # never let bookkeeping kill a scan
            bad(f"Could not store result: {e}")
            return
        n = sum(1 for ln in text.splitlines() if ln.strip()) or (1 if text.strip() else 0)
        stored(self.lvl1, self.lvl3 or self.lvl2, n)


def feed_subdomains(target, names: Iterable[str], source: str = "") -> list[str]:
    """Record freshly discovered hostnames to the shared "subdom" bus.

    Keeps only real names under the target's registrable domain (drops IPs and
    wildcards), lower-cased and deduped, prints a one-line note, and stores them
    where the Subdomain Takeover and Same-Site Scripting modules read. Several
    producers feed this one list: the Subdomain Gatherer, the TLS certificate
    (sslcert / ssltlsscan) and Shodan (shodan / shodandb). Returns what was added.
    """
    dom = domain(target).lower()
    clean = {
        n.strip().lower().rstrip(".") for n in names
        if n and not is_ip(n.strip()) and not n.strip().startswith("*.")
    }
    kept = sorted(n for n in clean if dom and (n == dom or n.endswith("." + dom)))
    if kept:
        tag = f" from {source}" if source else ""
        info(f"Adding {len(kept)} hostname(s){tag} to the subdomain database "
             "(reused by the Subdomain Takeover and Same-Site Scripting modules).")
        Recorder(target, ACTIVE, "subdom")(kept)
    return kept


def recorded(target, section: tuple[str, str], lvl2: str, lvl3: str = "") -> list[str]:
    """Every distinct line recorded for this target + module, read from the
    session database -- the reader counterpart of Recorder.

    Unions all batches, so several producers feed one list: the Subdomain
    Gatherer, the TLS certificate (sslcert) and Shodan (shodandb) all record
    under "subdom", and a later module reads the combined set. Returns [] if
    nothing is stored.

        subs = kit.recorded(target, kit.ACTIVE, "subdom")
    """
    _, lvl1 = section
    h = host(target)
    try:
        grouped = fetch_results(database, h)
    except Exception as e:  # never let a read kill a scan
        bad(f"Could not read stored results: {e}")
        return []
    rows = [r for r in grouped.get(h, [])
            if r[1] == lvl1 and r[2] == lvl2 and (r[3] or "") == (lvl3 or "")]
    # union every batch (across producers and re-runs), deduped, order-preserved:
    # the Subdomain Gatherer, the TLS certificate and Shodan all feed one list.
    seen, out = set(), []
    for r in sorted(rows, key=lambda r: r[4]):      # oldest batch first
        data = r[5]
        text = data.decode(errors="replace") if isinstance(data, bytes) else str(data)
        for ln in text.splitlines():
            ln = ln.strip()
            if ln and ln not in seen:
                seen.add(ln)
                out.append(ln)
    return out


# --------------------------------------------------------------------------
# files
# --------------------------------------------------------------------------

def wordlist(path: str) -> list[str]:
    """Non-empty, non-comment lines of a wordlist (deduplicated, ordered)."""
    try:
        with open(path, encoding="utf-8", errors="ignore") as fh:
            lines = (line.strip() for line in fh)
            return list(dict.fromkeys(l for l in lines if l and not l.startswith("#")))
    except OSError as e:
        bad(f"Cannot read wordlist {path}: {e.strerror or e}")
        return []


def logdir(target) -> str:
    """tmp/logs/<host>-logs/, created on demand."""
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", host(target)) or "target"
    path = os.path.join("tmp", "logs", f"{safe}-logs")
    os.makedirs(path, exist_ok=True)
    return path


# --------------------------------------------------------------------------
# externals
# --------------------------------------------------------------------------

def apikey(name: str, quiet: bool = False) -> str:
    """API credential from the environment: $TIDOS_<NAME>, then $<NAME>.

    Returns "" when the key is not configured, and says so unless `quiet`
    (for optional keys whose absence the caller reports itself).
    Keys are never stored in the repository; see docs/setup.md.
    """
    value = (os.environ.get(f"TIDOS_{name}") or os.environ.get(name) or "").strip()
    if not value and not quiet:
        bad(f"{name} is not set: export TIDOS_{name}=... (see docs/setup.md)")
    return value


def run_tool(args: list[str], timeout: float = 120, cwd: str | None = None):
    """Run an external tool without a shell.

    Returns the subprocess.CompletedProcess (stdout, stderr, returncode) or
    None, after saying why, when the tool is missing or times out.
    """
    if not shutil.which(args[0]):
        bad(f"'{args[0]}' is not installed or not in PATH.")
        return None
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout, cwd=cwd)
    except subprocess.TimeoutExpired:
        bad(f"'{os.path.basename(args[0])}' timed out after {timeout:.0f}s.")
        return None
    except OSError as e:
        # fork/exec or resource failures (e.g. EAGAIN under load, permission
        # denied) -- degrade gracefully instead of raising into the caller so
        # a transient tool hiccup never aborts a module or a run-all phase.
        bad(f"'{os.path.basename(args[0])}' could not run: {type(e).__name__}: {e}")
        return None


def command(args: list[str], timeout: float = 120) -> str | None:
    """Run an external tool without a shell; stdout on success, None otherwise."""
    res = run_tool(args, timeout)
    if res is None:
        return None
    if res.returncode != 0 and not res.stdout:
        bad(f"'{args[0]}' failed: {res.stderr.strip() or res.returncode}")
        return None
    return res.stdout


HACKERTARGET = "https://api.hackertarget.com"
_HT_FAIL = ("error", "api count exceeded", "valid api key", "invalid")
_HT_EMPTY = ("no records", "no dns a records", "no results")


def hackertarget(endpoint: str, query: str, timeout: float = 30) -> str | None:
    """Plain-text answer of a HackerTarget API endpoint.

    Returns the text, "" when the API found nothing, or None (after saying
    why) on network errors, quota exhaustion or API errors. Uses
    HACKERTARGET_API_KEY when configured, the free tier otherwise.
    """
    params = {"q": query}
    key = apikey("HACKERTARGET_API_KEY", quiet=True)
    if key:
        params["apikey"] = key
    try:
        resp = http(timeout=timeout).get(f"{HACKERTARGET}/{endpoint}/", params=params)
    except Exception as e:
        bad(f"HackerTarget API unreachable: {type(e).__name__}")
        return None
    text = resp.text.strip()
    low = text.lower()
    if resp.status_code != 200 or low.startswith(_HT_FAIL):
        bad(f"HackerTarget API: {text.splitlines()[0] if text else resp.status_code}")
        return None
    return "" if low.startswith(_HT_EMPTY) else text


RIPESTAT = "https://stat.ripe.net/data/{}/data.json"


def ripestat(call: str, resource: str, timeout: float = 20) -> dict | None:
    """`data` object of a keyless RIPEstat data call, or None (after saying why).

        asns = ripestat("network-info", "8.8.8.8")["asns"]

    Useful calls: network-info, prefix-overview, abuse-contact-finder, whois.
    """
    try:
        resp = http(timeout=timeout).get(RIPESTAT.format(call), params={"resource": resource})
        resp.raise_for_status()
        return resp.json().get("data")
    except Exception as e:
        bad(f"RIPEstat {call} failed: {str(e)[:120] or type(e).__name__}")
        return None


# --------------------------------------------------------------------------
# favicon hashing (Shodan http.favicon.hash pivot)
# --------------------------------------------------------------------------

def mmh3_32(data: bytes, seed: int = 0) -> int:
    """MurmurHash3 x86_32 (signed), matching mmh3.hash -- used for favicon hashes.

    Shodan indexes favicons by this hash, so the same value pivots to every
    other host serving the same icon (Shodan 'http.favicon.hash:<n>').
    """
    c1, c2 = 0xCC9E2D51, 0x1B873593
    h1 = seed & 0xFFFFFFFF
    rounded = (len(data) // 4) * 4
    for i in range(0, rounded, 4):
        k1 = int.from_bytes(data[i:i + 4], "little")
        k1 = (k1 * c1) & 0xFFFFFFFF
        k1 = ((k1 << 15) | (k1 >> 17)) & 0xFFFFFFFF
        k1 = (k1 * c2) & 0xFFFFFFFF
        h1 ^= k1
        h1 = ((h1 << 13) | (h1 >> 19)) & 0xFFFFFFFF
        h1 = (h1 * 5 + 0xE6546B64) & 0xFFFFFFFF
    k1 = 0
    tail = data[rounded:]
    if len(tail) >= 3:
        k1 ^= tail[2] << 16
    if len(tail) >= 2:
        k1 ^= tail[1] << 8
    if len(tail) >= 1:
        k1 ^= tail[0]
        k1 = (k1 * c1) & 0xFFFFFFFF
        k1 = ((k1 << 15) | (k1 >> 17)) & 0xFFFFFFFF
        k1 = (k1 * c2) & 0xFFFFFFFF
        h1 ^= k1
    h1 ^= len(data)
    h1 ^= h1 >> 16
    h1 = (h1 * 0x85EBCA6B) & 0xFFFFFFFF
    h1 ^= h1 >> 13
    h1 = (h1 * 0xC2B2AE35) & 0xFFFFFFFF
    h1 ^= h1 >> 16
    return h1 - 0x100000000 if h1 & 0x80000000 else h1


def favicon_hash(target) -> int | None:
    """Shodan-style favicon hash of the target's /favicon.ico (None when none
    is served). Prints the value and the Shodan pivot query; shared by the CMS
    detector and the web-technology fingerprinter."""
    url = as_url(target).rstrip("/") + "/favicon.ico"
    info("Fetching /favicon.ico for hash fingerprinting...")
    try:
        r = http().get(url)
    except Exception as e:
        warn(f"Could not fetch the favicon: {type(e).__name__}")
        return None
    if r.status_code != 200 or not r.content:
        warn("The target does not serve a favicon.")
        return None
    h = mmh3_32(base64.encodebytes(r.content))
    found("Favicon hash (Shodan http.favicon.hash)", h)
    info(f"Pivot to other hosts with the same stack: Shodan 'http.favicon.hash:{h}'")
    return h


# --------------------------------------------------------------------------
# NVD -- best-effort CVE correlation for locally detected service versions
# --------------------------------------------------------------------------

NVD_API = "https://services.nvd.nist.gov/rest/json/cves/2.0"
_nvd_last = 0.0


def _nvd_throttle() -> None:
    """Space NVD calls out: 5 requests / 30 s keyless, 50 with a key."""
    global _nvd_last
    interval = 0.8 if apikey("NVD_API_KEY", quiet=True) else 6.5
    wait = _nvd_last + interval - time.monotonic()
    if wait > 0:
        time.sleep(wait)
    _nvd_last = time.monotonic()


def _nvd_cvss(metrics: dict) -> tuple[str, str]:
    """Best available (score, severity) from an NVD CVE's metrics block."""
    for key in ("cvssMetricV31", "cvssMetricV30", "cvssMetricV2"):
        entries = metrics.get(key) or []
        if entries:
            data = entries[0].get("cvssData") or {}
            score = data.get("baseScore")
            sev = (data.get("baseSeverity") or entries[0].get("baseSeverity") or "").upper()
            return ("" if score is None else str(score)), sev
    return "", ""


def nvd_cves(keyword: str = "", cpe: str = "", limit: int = 10, timeout: float = 30):
    """Known CVEs for a product from the NVD, worst first.

    Pass a free-text `keyword` ('OpenSSH 8.9') or an exact `cpe` name. Returns
    a list of (cve_id, cvss, severity) -- empty when nothing matched -- or None
    (after saying why) on a network/API error. Keyless; TIDOS_NVD_API_KEY lifts
    the rate limit. Keyword matching is approximate: treat hits as leads.
    """
    params: dict = {"resultsPerPage": limit}
    if cpe:
        params["cpeName"] = cpe
    elif keyword:
        params["keywordSearch"] = keyword
    else:
        return []
    headers = {}
    key = apikey("NVD_API_KEY", quiet=True)
    if key:
        headers["apiKey"] = key
    _nvd_throttle()
    try:
        resp = http(timeout=timeout, headers=headers).get(NVD_API, params=params)
        if resp.status_code in (403, 429):
            bad("NVD rate limit hit; set TIDOS_NVD_API_KEY for a higher quota.")
            return None
        resp.raise_for_status()
        vulns = resp.json().get("vulnerabilities") or []
    except Exception as e:
        bad(f"NVD lookup failed: {str(e)[:120] or type(e).__name__}")
        return None
    out = []
    for v in vulns:
        cve = v.get("cve") or {}
        cid = cve.get("id")
        if cid:
            cvss, sev = _nvd_cvss(cve.get("metrics") or {})
            out.append((cid, cvss, sev))
    out.sort(key=lambda c: float(c[1]) if c[1] else -1.0, reverse=True)
    return out


def correlate_cves(products, per_product: int = 8, max_products: int = 6) -> dict:
    """Best-effort CVE correlation for detected 'name version' strings.

    For each product carrying a version, queries the NVD and prints the matching
    CVEs (worst first). Returns {product: [(id, cvss, severity), ...]} for the
    hits. Only versioned products are queried, deduped and capped; the lookups
    are throttled to respect NVD's keyless rate limit. Version matching is
    approximate, so the output is leads to confirm, not proof.
    """
    products = [p.strip() for p in dict.fromkeys(products) if p and re.search(r"\d", p)]
    if not products:
        return {}
    dropped = products[max_products:]
    products = products[:max_products]
    key = apikey("NVD_API_KEY", quiet=True)
    info(f"Correlating {len(products)} detected version(s) against the NVD..."
         + ("" if key else " (keyless rate limits apply; set TIDOS_NVD_API_KEY to speed this up)"))
    results: dict = {}
    for product in products:
        cves = nvd_cves(keyword=product, limit=per_product)
        if cves is None:            # network/API error already reported
            break
        if cves:
            warn(f"{product}: {len(cves)} known CVE(s) (approximate match) -> "
                 + ", ".join(cid + (f" CVSS {cvss}" if cvss else "") for cid, cvss, _ in cves))
            results[product] = cves
        else:
            bullet(f"{product}: no CVEs matched")
    if dropped:
        info(f"{len(dropped)} more version(s) not checked (cap {max_products}): "
             + ", ".join(dropped))
    if not results:
        info("No CVEs correlated from the detected versions.")
    return results
