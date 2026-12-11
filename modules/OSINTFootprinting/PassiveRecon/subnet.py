#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
#-:-:-:-:-:-:-:-:-:-:-:-:#
#    TIDoS Framework     #
#-:-:-:-:-:-:-:-:-:-:-:-:#

# This module requires TIDoS Framework
# https://github.com/0xInfection/TIDoS-Framework

"""Subnet enumeration -- passive recon (HackerTarget subnet calculator)."""

from core.methods import modkit as kit
from core.methods.print import posintpas

info = ("Enumerate the target's network: the CIDR maths from HackerTarget plus the "
        "authoritative announced prefix, origin ASN, AS holder and network abuse contact "
        "from RIPEstat (keyless).")
searchinfo = "Subnet Enumeration"
properties = {
    "MASK": ["CIDR prefix length of the network to calculate (e.g. 24; none = host only)", ""],
}


def network_ownership(ip: str) -> dict:
    """Announced prefix, origin ASN(s), AS holder and abuse contact (RIPEstat)."""
    info = kit.ripestat("network-info", ip)
    if not info:
        return {}
    asns = info.get("asns") or []
    prefix = info.get("prefix", "")
    holders = []
    if prefix:
        overview = kit.ripestat("prefix-overview", prefix)
        holders = [a.get("holder") for a in (overview or {}).get("asns") or [] if a.get("holder")]
    abuse = kit.ripestat("abuse-contact-finder", ip)
    contacts = (abuse or {}).get("abuse_contacts") or []
    out = {
        "Announced prefix": prefix,
        "Origin ASN": ", ".join("AS" + str(a) for a in asns),
        "AS holder": ", ".join(holders),
        "Abuse contact": ", ".join(contacts),
    }
    return {k: v for k, v in out.items() if v}


def subnet(web):
    posintpas("subnet enumeration")
    record = kit.Recorder(web, kit.PASSIVE, "subnet")
    host = kit.host(web)
    mask = kit.option(properties, "MASK", "CIDR prefix length (e.g. 24)", "")
    ip = host if kit.is_ip(host) else kit.resolve(web)
    query = host
    if mask:  # the API only takes CIDRs of IP addresses
        if not ip:
            kit.bad(f"Could not resolve {host}.")
            return {}
        query = f"{ip}/{mask.lstrip('/')}"

    kit.info(f"Getting subnet class info for {query} ...")
    result = kit.hackertarget("subnetcalc", query)
    rows = {}
    if result:
        rows = dict(line.split("=", 1) for line in result.splitlines() if "=" in line)
        rows = {k.strip(): v.strip() for k, v in rows.items()}
        if rows:
            kit.kv_table(rows.items())

    net = network_ownership(ip) if ip else {}
    if net:
        kit.good("Network ownership (RIPEstat):")
        kit.kv_table(net.items())

    if not rows and not net:
        kit.bad("No results found!")
        record("No results found.")
        return {}
    record(str({"subnetcalc": rows, "network": net}))
    return {**rows, **net}


def attack(web):
    subnet(web)
