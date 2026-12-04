#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
#-:-:-:-:-:-:-:-:-:-:-:-:#
#    TIDoS Framework     #
#-:-:-:-:-:-:-:-:-:-:-:-:#

# This module requires TIDoS Framework
# https://github.com/0xInfection/TIDoS-Framework

"""Shodan InternetDB -- passive host intelligence (keyless)."""

from __future__ import annotations

from core.methods import modkit as kit
from core.methods.print import posintpas

info = ("Passive host intelligence from Shodan's keyless InternetDB API: the open ports, "
        "known CVEs, software CPEs, tags and extra hostnames Shodan saw on the target's IP "
        "during its last scan. Nothing is sent to the target -- the data comes from Shodan, "
        "so it is a free passive alternative to an active port scan. No API key required.")
searchinfo = "Shodan InternetDB"
properties = {}

ENDPOINT = "https://internetdb.shodan.io/{}"


def lookup(session, ip: str) -> dict:
    """InternetDB record for an IP, or {} when Shodan has never scanned it (404)."""
    resp = session.get(ENDPOINT.format(ip))
    if resp.status_code == 404:
        return {}
    resp.raise_for_status()
    return resp.json()


def shodandb(web):
    posintpas("shodan internetdb")
    record = kit.Recorder(web, kit.PASSIVE, "shodandb")
    name = kit.host(web)
    ip = name if kit.is_ip(name) else kit.resolve(web)
    if not ip:
        kit.bad(f"Could not resolve {name}.")
        record(f"Could not resolve {name}.")
        return {}

    kit.info(f"Querying Shodan InternetDB for {name} ({ip})...")
    try:
        data = lookup(kit.http(timeout=20), ip)
    except Exception as e:  # network error, rate limit, bad JSON
        kit.bad(f"InternetDB lookup failed: {str(e)[:120] or type(e).__name__}")
        return {}
    if not data:
        kit.good(f"Shodan has no record for {ip} (never scanned, or no exposed services).")
        record(f"No Shodan InternetDB record for {ip}.")
        return {}

    ports = sorted(data.get("ports") or [])
    hostnames = data.get("hostnames") or []
    tags = data.get("tags") or []
    cpes = data.get("cpes") or []
    vulns = sorted(data.get("vulns") or [])

    kit.good(f"Shodan InternetDB record for {ip}:")
    if ports:
        kit.found("Open ports", ", ".join(str(p) for p in ports))
    if hostnames:
        kit.found("Hostnames", ", ".join(hostnames))
        kit.feed_subdomains(web, hostnames, source="Shodan InternetDB")
    if tags:
        kit.found("Tags", ", ".join(tags))
    if cpes:
        kit.good(f"Software / CPEs ({len(cpes)}):")
        for c in cpes:
            kit.bullet(c)
    if vulns:
        kit.warn(f"Known vulnerabilities ({len(vulns)}):")
        for v in vulns:
            kit.bullet(v)
    else:
        kit.good("No CVEs reported by Shodan for this host.")

    record(str({"ip": ip, "ports": ports, "hostnames": hostnames,
                "tags": tags, "cpes": cpes, "vulns": vulns}))
    return data


def attack(web):
    shodandb(web)
