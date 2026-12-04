#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
#-:-:-:-:-:-:-:-:-:-:-:-:#
#    TIDoS Framework     #
#-:-:-:-:-:-:-:-:-:-:-:-:#

# This module requires TIDoS Framework
# https://github.com/0xInfection/TIDoS-Framework

"""DNS record lookup (DNS-over-HTTPS) -- passive recon."""

from __future__ import annotations

from core.methods import modkit as kit
from core.methods.print import posintpas

info = ("Lookup the public DNS records of the target's domain via DNS-over-HTTPS, "
        "cross-checked against HackerTarget's free dnslookup and enriched with "
        "AlienVault OTX passive DNS (historical resolutions). When "
        "TIDOS_DNSDUMPSTER_API_KEY is set, DNSDumpster host records are added too. "
        "The last three are keyless except DNSDumpster; see docs/setup.md.")
searchinfo = "DNS Lookup Module"
properties = {
    "RESOLVER": ["DNS-over-HTTPS JSON endpoint", ""],
}

DEFAULT_RESOLVER = "https://dns.google/resolve"
TYPES = {"A": 1, "AAAA": 28, "CNAME": 5, "NS": 2, "MX": 15, "TXT": 16, "SOA": 6, "CAA": 257}


def query(session, resolver: str, name: str, rtype: str) -> list[str]:
    resp = session.get(resolver, params={"name": name, "type": rtype},
                       headers={"Accept": "application/dns-json"})
    resp.raise_for_status()
    data = resp.json()
    return [a["data"] for a in data.get("Answer", []) if a.get("type") == TYPES[rtype]]


def hackertarget_records(domain: str) -> dict[str, list[str]]:
    """DNS records from HackerTarget's keyless dnslookup, as {TYPE: [values]}."""
    text = kit.hackertarget("dnslookup", domain, timeout=20)
    if not text:
        return {}
    out: dict[str, list[str]] = {}
    for line in text.splitlines():
        if " : " in line:
            rtype, _, value = line.partition(" : ")
            out.setdefault(rtype.strip(), []).append(value.strip())
    return out


def passive_dns(session, domain: str) -> list[tuple[str, str, str]]:
    """Historical resolutions from AlienVault OTX passive DNS (keyless):
    (hostname, ip, last-seen date)."""
    r = session.get(
        f"https://otx.alienvault.com/api/v1/indicators/domain/{domain}/passive_dns",
        timeout=20)
    r.raise_for_status()
    out = []
    for rec in r.json().get("passive_dns", []):
        addr = rec.get("address", "")
        if addr:
            out.append((rec.get("hostname", "") or domain, addr, (rec.get("last") or "")[:10]))
    return out


def dnsdumpster_records(session, domain: str) -> list[tuple[str, str, str]]:
    """Host records from the DNSDumpster API (needs TIDOS_DNSDUMPSTER_API_KEY):
    (section, hostname, comma-joined IPs)."""
    key = kit.apikey("DNSDUMPSTER_API_KEY", quiet=True)
    r = session.get(f"https://api.dnsdumpster.com/domain/{domain}",
                    headers={"X-API-Key": key}, timeout=20)
    r.raise_for_status()
    j = r.json()
    out = []
    for section in ("a", "cname", "ns", "mx"):
        for rec in j.get(section) or []:
            if not isinstance(rec, dict):
                continue
            ips = ", ".join(ip.get("ip", "") if isinstance(ip, dict) else str(ip)
                            for ip in (rec.get("ips") or []))
            out.append((section.upper(), rec.get("host", ""), ips))
    return out


def dnschk(web):
    posintpas("dns lookup")
    domain = kit.domain(web)
    resolver = kit.option(properties, "RESOLVER", "DoH resolver", DEFAULT_RESOLVER)
    session = kit.http()

    kit.info(f"Looking up DNS records of {domain} via {resolver}...")
    records: dict[str, list[str]] = {}
    for rtype in TYPES:
        try:
            answers = query(session, resolver, domain, rtype)
        except Exception as e:
            kit.bad(f"{rtype} lookup failed: {e}")
            continue
        if answers:
            records[rtype] = answers

    # cross-check with HackerTarget's free dnslookup (keyless)
    try:
        for rtype, values in hackertarget_records(domain).items():
            merged = records.get(rtype, [])
            merged += [v for v in values if v not in merged]
            if merged:
                records[rtype] = merged
    except Exception as e:
        kit.bad(f"HackerTarget dnslookup failed: {str(e)[:120] or type(e).__name__}")

    for rtype, answers in records.items():
        kit.good(f"{rtype} Records")
        for a in answers:
            kit.bullet(a)

    # resolve the mail / name servers too, like DNSDumpster's host table
    hosts = {r.split()[-1].rstrip(".") for r in records.get("MX", []) + records.get("NS", [])}
    hosts.discard("")
    host_ips = {}
    for h in sorted(hosts):
        try:
            host_ips[h] = query(session, resolver, h, "A")
        except Exception:
            continue
    if host_ips:
        kit.good("Host Records (A)")
        for h, ips in host_ips.items():
            kit.bullet(f"{h} ({', '.join(ips) or 'no A record'})")

    # passive DNS -- historical resolutions (AlienVault OTX, keyless)
    history = []
    try:
        history = passive_dns(session, domain)
    except Exception as e:
        kit.bad(f"OTX passive DNS failed: {str(e)[:120] or type(e).__name__}")
    if history:
        kit.good(f"Passive DNS (historical, {len(history)} records)")
        for host, addr, last in history[:25]:
            kit.bullet(f"{host} -> {addr}" + (f"  (last {last})" if last else ""))

    # DNSDumpster host records (key-gated)
    ddump = []
    if kit.apikey("DNSDUMPSTER_API_KEY", quiet=True):
        try:
            ddump = dnsdumpster_records(session, domain)
        except Exception as e:
            kit.bad(f"DNSDumpster failed: {str(e)[:120] or type(e).__name__}")
        if ddump:
            kit.good(f"DNSDumpster host records ({len(ddump)})")
            for sect, host, ips in ddump:
                kit.bullet(f"[{sect}] {host}" + (f" ({ips})" if ips else ""))

    if not records and not history and not ddump:
        kit.bad("No standard publicly recorded DNS records found.")
        return {}

    # feed every hostname we discovered (CNAMEs, mail/name servers, OTX passive
    # DNS and DNSDumpster host records) into the shared subdomain bus; the feeder
    # keeps only names under the target domain and drops IPs/wildcards.
    discovered = set(hosts)
    discovered.update(records.get("CNAME", []))
    discovered.update(h for h, _, _ in history)
    discovered.update(h for _, h, _ in ddump)
    kit.feed_subdomains(web, discovered, source="DNS / OTX / DNSDumpster")

    kit.Recorder(web, kit.PASSIVE, "dnschk")(str({
        **records, "HOST": host_ips, "PASSIVE_DNS": history, "DNSDUMPSTER": ddump}))
    return records


def attack(web):
    dnschk(web)
