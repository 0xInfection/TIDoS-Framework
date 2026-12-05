#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
#-:-:-:-:-:-:-:-:-:-:-:-:#
#    TIDoS Framework     #
#-:-:-:-:-:-:-:-:-:-:-:-:#

# This module requires TIDoS Framework
# https://github.com/0xInfection/TIDoS-Framework

"""Hash identifier -- name the likely algorithm(s) and optionally dictionary-crack."""

from __future__ import annotations

import hashlib
import re

from core.methods import modkit as kit

info = ("Identifies the likely algorithm behind a hash from its format (length, charset and "
        "any prefix): MD5/NTLM, SHA-1/2/3 family, BLAKE2, bcrypt, Argon2, the *crypt schemes, "
        "MySQL and LDAP digests, and more. Set CRACK=y to also run a dictionary attack against "
        "common unsalted algorithms (MD5, NTLM, SHA-1/224/256/384/512 and SHA3-256/512) using "
        "WORDLIST. Everything runs offline. Set HASH to run non-interactively.")
searchinfo = "Hash Identifier"
properties = {
    "HASH": ["Hash digest to identify (empty: prompt)", ""],
    "CRACK": ["Dictionary-crack simple unsalted hashes: y/n (default n)", ""],
    "WORDLIST": ["Wordlist for the dictionary attack", "files/brute-db/common_passwords.lst"],
}


def _hexlen(n: int) -> re.Pattern:
    return re.compile(rf"^[0-9a-fA-F]{{{n}}}$")


# (matcher, [candidate algorithms, likeliest first]); prefix schemes before raw hex
SIGNATURES = [
    (re.compile(r"^\$2[aby]\$\d{2}\$[./A-Za-z0-9]{53}$"), ["bcrypt"]),
    (re.compile(r"^\$argon2(id|i|d)\$"), ["Argon2"]),
    (re.compile(r"^\$6\$"), ["sha512crypt"]),
    (re.compile(r"^\$5\$"), ["sha256crypt"]),
    (re.compile(r"^\$1\$"), ["md5crypt"]),
    (re.compile(r"^\$y\$"), ["yescrypt"]),
    (re.compile(r"^\*[0-9A-Fa-f]{40}$"), ["MySQL4.1+ (SHA-1 of SHA-1)"]),
    (re.compile(r"^\{SHA\}[A-Za-z0-9+/]{27}=$"), ["LDAP {SHA} (Base64 SHA-1)"]),
    (re.compile(r"^\{SSHA\}[A-Za-z0-9+/]+=*$"), ["LDAP {SSHA} (salted SHA-1)"]),
    (_hexlen(32), ["MD5", "NTLM", "MD4", "LM", "MD2"]),
    (_hexlen(40), ["SHA-1", "MySQL5", "RIPEMD-160", "Tiger-160"]),
    (_hexlen(56), ["SHA-224", "SHA3-224"]),
    (_hexlen(64), ["SHA-256", "SHA3-256", "BLAKE2s", "RIPEMD-256"]),
    (_hexlen(96), ["SHA-384", "SHA3-384"]),
    (_hexlen(128), ["SHA-512", "SHA3-512", "BLAKE2b", "Whirlpool"]),
    (_hexlen(16), ["MySQL3.23", "CRC-64 / half-hash"]),
]


def identify(digest: str) -> list[str]:
    """Candidate algorithms for a digest, likeliest first, or [] if unrecognised."""
    d = digest.strip()
    for matcher, names in SIGNATURES:
        if matcher.match(d):
            return names
    return []


def _digests(word: str, length: int) -> list[tuple[str, str]]:
    """Unsalted digests of `word` that produce a hash of hex `length`, as (algo, hex)."""
    b = word.encode("utf-8", "surrogatepass")
    out: list[tuple[str, str]] = []
    if length == 32:
        out.append(("MD5", hashlib.md5(b).hexdigest()))
        try:  # md4 (NTLM) may be unavailable in hardened OpenSSL builds
            out.append(("NTLM", hashlib.new("md4", word.encode("utf-16-le")).hexdigest()))
        except ValueError:
            pass
    elif length == 40:
        out.append(("SHA-1", hashlib.sha1(b).hexdigest()))
    elif length == 56:
        out.append(("SHA-224", hashlib.sha224(b).hexdigest()))
    elif length == 64:
        out.append(("SHA-256", hashlib.sha256(b).hexdigest()))
        out.append(("SHA3-256", hashlib.sha3_256(b).hexdigest()))
    elif length == 96:
        out.append(("SHA-384", hashlib.sha384(b).hexdigest()))
    elif length == 128:
        out.append(("SHA-512", hashlib.sha512(b).hexdigest()))
        out.append(("SHA3-512", hashlib.sha3_512(b).hexdigest()))
    return out


def crack(digest: str, words: list[str]) -> tuple[str, str] | None:
    """(plaintext, algorithm) whose unsalted digest matches, or None."""
    target = digest.strip().lower()
    if not re.fullmatch(r"[0-9a-f]+", target):
        return None
    length = len(target)
    for word in words:
        for algo, dg in _digests(word, length):
            if dg == target:
                return word, algo
    return None


def attack(web):
    digest = kit.option(properties, "HASH", "Enter the hash to identify").strip()
    if not digest:
        kit.bad("No hash given; set HASH or run interactively.")
        return

    kit.info("Identifying hash...")
    names = identify(digest)
    if names:
        kit.found("Likely algorithm(s)", ", ".join(names))
    else:
        kit.bad("Could not match a known hash format (not plain hex, or an unknown scheme).")

    if not kit.option(properties, "CRACK", "Dictionary-crack it? (y/n)", "n").lower().startswith("y"):
        return

    path = kit.option(properties, "WORDLIST", "Wordlist", "files/brute-db/common_passwords.lst")
    words = kit.wordlist(path)
    if not words:
        kit.bad("No wordlist to crack against.")
        return
    kit.info(f"Trying {len(words)} candidate(s) against common unsalted algorithms...")
    hit = crack(digest, words)
    if hit:
        word, algo = hit
        kit.good("Hash cracked!")
        kit.found("Plaintext", repr(word))
        kit.found("Algorithm", algo)
    else:
        kit.bad("Not cracked with this wordlist (or the algorithm is salted / unsupported).")
