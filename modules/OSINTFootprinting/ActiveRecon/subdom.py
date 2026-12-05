#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
#-:-:-:-:-:-:-:-:-:-:-:-:#
#    TIDoS Framework     #
#-:-:-:-:-:-:-:-:-:-:-:-:#

# This module requires TIDoS Framework
# https://github.com/0xInfection/TIDoS-Framework

"""Subdomain gatherer -- concurrent DNS bruteforce plus passive sources."""

import os
import re
import socket
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed

import core.variables as variables
from core.methods import modkit as kit
from core.methods.print import posintact

info = ("Finds subdomains of the target's domain by concurrent DNS bruteforce "
        "(wildcard DNS aware) and passive sources. Keyless sources: HackerTarget, "
        "crt.sh and CertSpotter (certificate transparency), AlienVault OTX (passive "
        "DNS), RapidDNS, urlscan.io and the Wayback Machine. Key-gated sources are "
        "queried too when their API key is set in the environment: SecurityTrails, "
        "VirusTotal, Chaos, Shodan and DNSDumpster (see docs/setup.md). Results are stored in the "
        "database and in tmp/logs/<host>-logs/<host>-subdomains.lst.")
searchinfo = "Subdomain Gatherer"
properties = {
    "WORDLIST": ["Wordlist of subdomain labels to bruteforce", ""],
    "BRUTE": ["Bruteforce subdomains over DNS (y/n)", ""],
    "PASSIVE": ["Query passive sources (keyless + any env-keyed) (y/n)", ""],
}

DEFAULT_WORDLIST = "files/fuzz-db/subdomain_paths.lst"
CLEAR_LINE = "\r\033[K"


def resolve(name):
    """Set of IPv4 addresses for `name` (empty if it does not resolve)."""
    try:
        return set(socket.gethostbyname_ex(name)[2])
    except (OSError, UnicodeError):
        return set()


def bruteforce(domain, labels):
    wildcard = resolve(f"{uuid.uuid4().hex[:16]}.{domain}")
    if wildcard:
        kit.warn(f"Wildcard DNS detected ({', '.join(sorted(wildcard))}); "
                 "ignoring hits that resolve only there.")

    names = [f"{label.strip('.')}.{domain}" for label in labels]
    workers = max(1, min(variables.processes, 64))
    progress = sys.stdout.isatty()
    found = {}
    kit.info(f"Bruteforcing {len(names)} names with {workers} threads...")
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(resolve, n): n for n in names}
        for done, fut in enumerate(as_completed(futures), 1):
            name, ips = futures[fut], fut.result()
            if ips and not ips <= wildcard:
                found[name] = ips
                if progress:
                    print(CLEAR_LINE, end="")
                kit.found("Subdomain found", f"{name}  [{', '.join(sorted(ips))}]")
            if progress:
                print(f"{CLEAR_LINE} [*] {done}/{len(names)} names checked", end="", flush=True)
    if progress:
        print(CLEAR_LINE, end="")
    return found


def hackertarget(session, domain):
    text = kit.hackertarget("hostsearch", domain, timeout=40)
    if text is None:
        return None  # kit already said why
    return [line.split(",")[0] for line in text.splitlines() if "," in line]


def crtsh(session, domain):
    r = session.get("https://crt.sh/", params={"q": f"%.{domain}", "output": "json"})
    r.raise_for_status()
    return [n for entry in r.json() for n in entry.get("name_value", "").split("\n")]


def certspotter(session, domain):
    """SSLMate CertSpotter -- a second certificate-transparency log set."""
    r = session.get("https://api.certspotter.com/v1/issuances",
                    params={"domain": domain, "include_subdomains": "true",
                            "expand": "dns_names"})
    r.raise_for_status()
    return [n for entry in r.json() for n in entry.get("dns_names", [])]


def alienvault(session, domain):
    """AlienVault OTX passive DNS -- names that were resolved, not just certificated."""
    r = session.get(
        f"https://otx.alienvault.com/api/v1/indicators/domain/{domain}/passive_dns")
    r.raise_for_status()
    return [rec.get("hostname", "") for rec in r.json().get("passive_dns", [])]


def rapiddns(session, domain):
    """RapidDNS -- scrape the subdomain table off the HTML page."""
    r = session.get(f"https://rapiddns.io/subdomain/{domain}", params={"full": "1"})
    r.raise_for_status()
    # Only start a match at a real token boundary, so URL-encoded junk in the
    # page (e.g. "%20mail2.example.com") can't yield "20mail2.example.com".
    host = re.compile(r"(?<![%A-Za-z0-9._-])([A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?\."
                      + re.escape(domain) + r")")
    return host.findall(r.text)


def urlscan(session, domain):
    """urlscan.io -- domains seen while scanning pages (keyless free tier)."""
    r = session.get("https://urlscan.io/api/v1/search/",
                    params={"q": f"domain:{domain}", "size": 1000})
    r.raise_for_status()
    out = []
    for res in r.json().get("results", []):
        page = res.get("page", {}) or {}
        if page.get("domain"):
            out.append(page["domain"])
    return out


def wayback(session, domain):
    """Wayback Machine CDX -- hostnames from archived URLs under the domain."""
    r = session.get("https://web.archive.org/cdx/search/cdx",
                    params={"url": f"*.{domain}", "output": "json",
                            "fl": "original", "collapse": "urlkey", "limit": 20000})
    r.raise_for_status()
    rows = r.json()
    out = []
    for row in rows[1:]:  # first row is the column header
        host = row[0].split("://")[-1].split("/")[0].split("@")[-1].split(":")[0]
        out.append(host)
    return out


def securitytrails(session, domain):
    """SecurityTrails subdomains API (needs TIDOS_SECURITYTRAILS_API_KEY)."""
    key = kit.apikey("SECURITYTRAILS_API_KEY", quiet=True)
    r = session.get(f"https://api.securitytrails.com/v1/domain/{domain}/subdomains",
                    headers={"APIKEY": key}, params={"children_only": "false"})
    r.raise_for_status()
    return [f"{label}.{domain}" for label in r.json().get("subdomains", [])]


def virustotal(session, domain):
    """VirusTotal v3 subdomains, paginated (needs TIDOS_VIRUSTOTAL_API_KEY)."""
    key = kit.apikey("VIRUSTOTAL_API_KEY", quiet=True)
    out = []
    url = f"https://www.virustotal.com/api/v3/domains/{domain}/subdomains?limit=40"
    for _ in range(25):  # page cap, so a huge domain can't loop forever
        r = session.get(url, headers={"x-apikey": key})
        r.raise_for_status()
        j = r.json()
        out += [d.get("id", "") for d in j.get("data", [])]
        url = (j.get("links") or {}).get("next")
        if not url:
            break
    return out


def chaos(session, domain):
    """ProjectDiscovery Chaos dataset (needs TIDOS_CHAOS_API_KEY)."""
    key = kit.apikey("CHAOS_API_KEY", quiet=True)
    r = session.get(f"https://dns.chaos.projectdiscovery.io/{domain}/subdomains",
                    headers={"Authorization": key})
    r.raise_for_status()
    return [f"{label}.{domain}" for label in r.json().get("subdomains", [])]


def shodan(session, domain):
    """Shodan DNS domain endpoint (needs TIDOS_SHODAN_API_KEY)."""
    key = kit.apikey("SHODAN_API_KEY", quiet=True)
    r = session.get(f"https://api.shodan.io/dns/domain/{domain}", params={"key": key})
    r.raise_for_status()
    return [f"{sub}.{domain}" if sub else domain
            for sub in r.json().get("subdomains", [])]


def dnsdumpster(session, domain):
    """DNSDumpster API (needs TIDOS_DNSDUMPSTER_API_KEY). The old scrape-based
    client no longer works against dnsdumpster.com, so this uses their free API,
    which returns host records in the a/cname/ns/mx sections."""
    key = kit.apikey("DNSDUMPSTER_API_KEY", quiet=True)
    r = session.get(f"https://api.dnsdumpster.com/domain/{domain}",
                    headers={"X-API-Key": key})
    r.raise_for_status()
    j = r.json()
    out = []
    for section in ("a", "cname", "ns", "mx"):
        for rec in j.get(section) or []:
            host = rec.get("host") if isinstance(rec, dict) else None
            if host:
                out.append(host)
    return out


# Keyless passive sources -- always queried.
KEYLESS_SOURCES = [
    ("HackerTarget", hackertarget),
    ("crt.sh", crtsh),
    ("CertSpotter", certspotter),
    ("AlienVault OTX", alienvault),
    ("RapidDNS", rapiddns),
    ("urlscan.io", urlscan),
    ("Wayback Machine", wayback),
]

# Key-gated sources -- (label, env var, fn); queried only when the key is set.
KEYED_SOURCES = [
    ("SecurityTrails", "SECURITYTRAILS_API_KEY", securitytrails),
    ("VirusTotal", "VIRUSTOTAL_API_KEY", virustotal),
    ("Chaos", "CHAOS_API_KEY", chaos),
    ("Shodan", "SHODAN_API_KEY", shodan),
    ("DNSDumpster", "DNSDUMPSTER_API_KEY", dnsdumpster),
]


def _select_sources():
    """(sources, skipped): keyless sources plus any key-gated source whose
    API key is set in the environment; `skipped` names the key-gated ones left
    out. Pure (no network), so the gating is unit-testable."""
    sources = list(KEYLESS_SOURCES)
    skipped = []
    for label, env, fn in KEYED_SOURCES:
        if kit.apikey(env, quiet=True):
            sources.append((label, fn))
        else:
            skipped.append(label)
    return sources, skipped


def passive(domain):
    session = kit.http(timeout=40)
    sources, skipped = _select_sources()
    if skipped:
        kit.info(f"Key-gated sources skipped (no API key set): {', '.join(skipped)}")

    names = set()
    for label, source in sources:
        kit.info(f"Querying {label}...")
        try:
            hits = source(session, domain)
        except Exception as e:
            kit.bad(f"{label} failed: {str(e)[:120] or type(e).__name__}")
            continue
        if hits is None:
            continue
        hits = {h.strip().lower().lstrip("*.") for h in hits}
        hits = {h for h in hits if h.endswith("." + domain)}
        kit.good(f"{label}: {len(hits)} subdomains")
        names |= hits
    return names


def subdom(web):
    posintact("subdomain gatherer")
    record = kit.Recorder(web, kit.ACTIVE, "subdom")
    domain = kit.domain(web)
    if kit.is_ip(domain):
        kit.bad("Target is an IP address; subdomain enumeration needs a domain name.")
        return []

    results = set()
    if kit.flag(properties, "BRUTE", "Bruteforce subdomains over DNS", True):
        labels = kit.wordlist(kit.option(properties, "WORDLIST", "Subdomain wordlist",
                                         DEFAULT_WORDLIST))
        if labels:
            results |= set(bruteforce(domain, labels))
    if kit.flag(properties, "PASSIVE", "Query passive sources", True):
        results |= passive(domain)

    subs = sorted(results)
    if not subs:
        kit.bad(f"No subdomains found for {domain}")
        record(f"No subdomains found for {domain}")
        return subs

    kit.good(f"{len(subs)} subdomains found for {domain}")
    for s in subs:
        kit.bullet(s)
    logs = kit.logdir(web)
    stem = os.path.basename(logs)[:-len("-logs")]
    path = os.path.join(logs, f"{stem}-subdomains.lst")
    with open(path, "w") as fh:
        fh.write("\n".join(subs) + "\n")
    kit.info(f"Saved to {path}")
    record(subs)
    return subs


def attack(web):
    subdom(web)
