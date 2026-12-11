#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
#-:-:-:-:-:-:-:-:-:-:-:-:#
#    TIDoS Framework     #
#-:-:-:-:-:-:-:-:-:-:-:-:#

# This module requires TIDoS Framework
# https://github.com/0xInfection/TIDoS-Framework

"""GeoIP lookup -- passive recon (ip-api.com, HackerTarget fallback)."""

from core.methods import modkit as kit
from core.methods.print import posintpas

info = ("Find where the target server is located and who owns the network. Uses the keyless "
        "ip-api.com (city, region, country, ISP, ASN, reverse DNS, and mobile/proxy/hosting "
        "flags), falling back to HackerTarget's basic GeoIP if it is unavailable.")
searchinfo = "GeoIP Lookup"
properties = {}

# ip-api's free tier is HTTP only; these are the fields we render.
IPAPI_FIELDS = ("status,message,country,regionName,city,zip,lat,lon,timezone,"
                "isp,org,as,asname,reverse,mobile,proxy,hosting,query")


def ipapi(session, ip: str) -> dict | None:
    """ip-api.com geolocation for an IP, or None when it reports failure."""
    resp = session.get(f"http://ip-api.com/json/{ip}", params={"fields": IPAPI_FIELDS})
    resp.raise_for_status()
    data = resp.json()
    return data if data.get("status") == "success" else None


def getgeoip(web):
    posintpas("geoip lookup")
    name = kit.host(web)
    ip = name if kit.is_ip(name) else kit.resolve(web)
    if not ip:
        kit.bad(f"Could not resolve {name}.")
        return {}

    kit.info(f"Looking up the GeoIP location of {name} ({ip})...")
    session = kit.http(timeout=20)

    # primary: ip-api.com (rich geo + network + hosting/proxy flags), keyless
    data = None
    try:
        data = ipapi(session, ip)
    except Exception as e:
        kit.bad(f"ip-api lookup failed: {str(e)[:120] or type(e).__name__}")
    if data:
        flags = [label for label, on in (("mobile", data.get("mobile")),
                                         ("proxy/VPN", data.get("proxy")),
                                         ("hosting/datacenter", data.get("hosting"))) if on]
        result = {
            "IP": data.get("query"),
            "Location": ", ".join(x for x in (data.get("city"), data.get("regionName"),
                                              data.get("country")) if x),
            "Postal code": data.get("zip"),
            "Coordinates": (f"{data.get('lat')}, {data.get('lon')}"
                            if data.get("lat") is not None else ""),
            "Timezone": data.get("timezone"),
            "ISP": data.get("isp"),
            "Organization": data.get("org"),
            "ASN": data.get("as"),
            "Reverse DNS": data.get("reverse"),
            "Flags": ", ".join(flags),
        }
        result = {k: v for k, v in result.items() if v}
        kit.good("GeoIP location found (ip-api.com):")
        kit.kv_table(result.items())
        kit.Recorder(web, kit.PASSIVE, "getgeoip")(str(result))
        return result

    # fallback: HackerTarget GeoIP (basic city/country)
    text = kit.hackertarget("geoip", ip)
    if text is None:
        return {}
    pairs = [l.split(":", 1) for l in text.splitlines() if ":" in l]
    if not pairs:
        kit.bad("No GeoIP data returned.")
        return {}
    result = {k.strip(): v.strip() for k, v in pairs}
    kit.good("GeoIP location found (HackerTarget):")
    for k, v in result.items():
        kit.found(k, v)
    kit.Recorder(web, kit.PASSIVE, "getgeoip")(text)
    return result


def attack(web):
    getgeoip(web)
