#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
#-:-:-:-:-:-:-:-:-:-:-:-:#
#    TIDoS Framework     #
#-:-:-:-:-:-:-:-:-:-:-:-:#

# This module requires TIDoS Framework
# https://github.com/0xInfection/TIDoS-Framework

"""HTTP methods lister -- what an OPTIONS request says the server allows."""

import requests

from core.methods import modkit as kit
from core.methods.print import posintact

info = ("Lists the HTTP methods the target allows (OPTIONS request; Allow, Public and "
        "CORS headers) and flags the risky ones.")
searchinfo = "HTTP Methods Lister"
properties = {}

RISKY = {"PUT", "DELETE", "TRACE", "TRACK", "CONNECT", "PATCH", "PROPFIND",
         "PROPPATCH", "MKCOL", "COPY", "MOVE", "LOCK", "UNLOCK", "SEARCH"}
HEADERS = ("Allow", "Public", "Access-Control-Allow-Methods")


def trace_echoed(status: int, body: str) -> bool:
    """True when a TRACE reply echoes the request -- the Cross-Site Tracing signal."""
    return status == 200 and "TRACE /" in body.upper()


def httpmethods(web):
    posintact("http methods")
    url = kit.url(web)
    record = kit.Recorder(web, kit.ACTIVE, "httpmethods")
    try:
        r = kit.http().options(url, allow_redirects=False)
    except requests.RequestException as e:
        kit.bad(f"OPTIONS request failed: {type(e).__name__}")
        return []

    methods = []
    for header in HEADERS:
        for m in r.headers.get(header, "").split(","):
            m = m.strip().upper()
            if m and m not in methods:
                methods.append(m)

    if methods:
        kit.good("The following HTTP methods are allowed...")
        for m in methods:
            kit.bullet(f"{m}  (risky)" if m in RISKY else m)
        risky = [m for m in methods if m in RISKY]
        if risky:
            kit.warn(f"Potentially dangerous methods enabled (per Allow header): {', '.join(risky)}")
    else:
        kit.warn(f"OPTIONS returned no Allow header (HTTP {r.status_code}); "
                 "the server may still honour methods -- verifying TRACE directly.")

    # Actively verify TRACE regardless of the Allow header -- servers often omit
    # it while still honouring it. An echoed request means Cross-Site Tracing.
    kit.info("Actively testing the TRACE method (Cross-Site Tracing check)...")
    notes = []
    try:
        tr = kit.http().request("TRACE", url, allow_redirects=False)
        if trace_echoed(tr.status_code, tr.text):
            kit.warn("TRACE is enabled and echoes the request -- vulnerable to Cross-Site Tracing (XST).")
            notes.append("TRACE: enabled (XST)")
            if "TRACE" not in methods:
                methods.append("TRACE")
        else:
            kit.good(f"TRACE is not exploitable (HTTP {tr.status_code}).")
    except requests.RequestException as e:
        kit.bad(f"TRACE request failed: {type(e).__name__}")

    if not methods and not notes:
        kit.bad("Could not enumerate any HTTP methods.")
        record("No HTTP methods enumerated.")
        return []
    record(", ".join(methods) + ("" if not notes else " | " + "; ".join(notes)))
    return methods


def attack(web):
    httpmethods(web)
