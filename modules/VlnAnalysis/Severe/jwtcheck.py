#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
#-:-:-:-:-:-:-:-:-:-:-:-:#
#    TIDoS Framework     #
#-:-:-:-:-:-:-:-:-:-:-:-:#

# This module requires TIDoS Framework
# https://github.com/0xInfection/TIDoS-Framework

"""JSON Web Token analyser -- 'none' algorithm and weak HMAC signing keys."""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import re

from core.methods import inject
from core.methods import modkit as kit
from core.methods import webinj
from core.methods.print import pvln

info = ("Analyses a JSON Web Token: decodes the header and claims, flags the unsigned 'none' "
        "algorithm, and brute-forces the HMAC signing key (HS256/384/512) against a wordlist so "
        "weak secrets are revealed (with the secret, any claim can be forged). Supply the token "
        "with TOKEN, or let the module read one from the target's Set-Cookie / Authorization "
        "header. All analysis is offline -- no forged token is sent to the target.")
searchinfo = "JWT Analyser"
properties = {
    "TOKEN": ["JWT to analyse (blank = read it from the target's cookies / Authorization header)", ""],
    "WORDLIST": ["HMAC secret wordlist for the key brute force", "files/brute-db/jwt_secrets.lst"],
    **kit.AUTH_OPTIONS,
}

JWT_RE = re.compile(r"eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]*")
_HASHES = {"HS256": hashlib.sha256, "HS384": hashlib.sha384, "HS512": hashlib.sha512}


def _b64url_decode(segment: str) -> bytes:
    return base64.urlsafe_b64decode(segment + "=" * (-len(segment) % 4))


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def parse(token: str):
    """(header, payload, parts) of a JWT, or None if it is not one."""
    parts = token.split(".")
    if len(parts) != 3 or not parts[0].startswith("eyJ"):
        return None
    try:
        header = json.loads(_b64url_decode(parts[0]))
        payload = json.loads(_b64url_decode(parts[1]))
    except (ValueError, binascii.Error, UnicodeDecodeError):
        return None
    if not isinstance(header, dict) or not isinstance(payload, dict):
        return None
    return header, payload, parts


def crack_hmac(parts: list[str], alg: str, secrets: list[str]) -> str | None:
    """The HMAC secret that signs this token, from `secrets`, or None."""
    hashmod = _HASHES.get(alg)
    if not hashmod or not parts[2]:
        return None
    signing_input = f"{parts[0]}.{parts[1]}".encode()
    want = parts[2]
    for secret in secrets:
        mac = hmac.new(secret.encode(), signing_input, hashmod).digest()
        if hmac.compare_digest(_b64url(mac), want):
            return secret
    return None


def discover_token(target, session) -> str:
    """A JWT from the target's Set-Cookie or Authorization header, or ''."""
    try:
        resp = session.get(kit.url(target), allow_redirects=True)
    except Exception as e:
        kit.warn(f"Could not fetch the target to look for a JWT: {type(e).__name__}")
        return ""
    haystack = "\n".join([resp.headers.get("Set-Cookie", ""),
                          resp.headers.get("Authorization", ""),
                          resp.text[:200000]])
    m = JWT_RE.search(haystack)
    return m.group(0) if m else ""


def jwtcheck(target):
    pvln("jwt analysis")
    record = kit.Recorder(target, kit.CRITICAL, "jwtcheck")
    session = webinj.session(properties)

    token = kit.option(properties, "TOKEN", "JWT to analyse (blank to read from the target)", "").strip()
    if not token:
        kit.info("No TOKEN set; looking for a JWT in the target's cookies / headers...")
        token = discover_token(target, session)
    if not token:
        kit.bad("No JWT supplied or found on the target. Set TOKEN=<jwt>.")
        record("No JWT analysed.")
        return []

    parsed = parse(token)
    if not parsed:
        kit.bad("That does not look like a JWT (expected three base64url parts: header.payload.signature).")
        record("Input was not a valid JWT.")
        return []
    header, payload, parts = parsed
    alg = str(header.get("alg", "")).upper()
    kit.found("Algorithm", header.get("alg", "?"))
    kit.info("Claims:")
    kit.kv_table(sorted((str(k), v) for k, v in payload.items()))

    issues = []
    if alg in ("NONE", ""):
        kit.warn("alg is 'none': the signature is not verified -- claims can be forged freely.")
        issues.append("alg:none accepted -- unsigned token, claims can be forged")
    elif alg in _HASHES:
        wordlist = kit.option(properties, "WORDLIST", "HMAC secret wordlist",
                              "files/brute-db/jwt_secrets.lst")
        secrets = kit.wordlist(wordlist)
        kit.info(f"Brute-forcing the {alg} signing key against {len(secrets)} candidate secret(s)...")
        secret = crack_hmac(parts, alg, secrets)
        if secret is not None:
            kit.found("Cracked signing key", repr(secret))
            kit.warn("The HMAC secret is weak: forge any token by re-signing with this key.")
            issues.append(f"weak {alg} signing key: {secret!r}")
        else:
            kit.good(f"{alg} signing key not found in the wordlist (no weak-secret finding).")
    else:
        kit.info(f"Algorithm {alg or '?'} is not HMAC; key brute force does not apply "
                 "(consider algorithm-confusion testing manually).")

    if issues:
        kit.good(f"{len(issues)} finding(s):")
        for i in issues:
            kit.bullet(i)
        record(issues)
    else:
        kit.bad("No JWT weaknesses found.")
        record("No JWT weaknesses found.")
    return issues


def attack(target):
    jwtcheck(target)
