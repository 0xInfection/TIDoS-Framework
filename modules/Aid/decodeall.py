#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
#-:-:-:-:-:-:-:-:-:-:-:-:#
#    TIDoS Framework     #
#-:-:-:-:-:-:-:-:-:-:-:-:#

# This module requires TIDoS Framework
# https://github.com/0xInfection/TIDoS-Framework

"""String decoder -- best-effort reverse of the encoder across common encodings."""

from __future__ import annotations

import base64
import binascii
import codecs
import gzip
import html
import re
from urllib.parse import unquote_plus

from core.methods import modkit as kit

info = ("Takes an encoded string and tries every common encoding in reverse (URL, HTML "
        "entities, Base64, Base64url, hex, octal, binary, decimal charcode, \\uXXXX escapes, "
        "gzip+Base64 and ROT13), showing each decoding that yields readable text. It is the "
        "inverse of the String Encoder. Set STRING to run non-interactively; otherwise you "
        "are prompted.")
searchinfo = "String Decoder"
properties = {"STRING": ["Text to decode (empty: prompt)", ""]}


def _printable(data: bytes) -> str | None:
    """Decode bytes to text only if it is (almost entirely) printable, else None."""
    try:
        s = data.decode("utf-8")
    except UnicodeDecodeError:
        return None
    if not s or "\x00" in s:
        return None
    ok = sum(ch.isprintable() or ch in "\r\n\t" for ch in s)
    return s if ok / len(s) >= 0.9 else None


def _url(text: str):
    out = unquote_plus(text)
    return out if out != text else None


def _html(text: str):
    out = html.unescape(text)
    return out if out != text else None


def _unicode(text: str):
    s = text.strip()
    if not re.search(r"\\[uU][0-9a-fA-F]{4}", s):
        return None
    # \uXXXX for BMP, \UXXXXXXXX for astral (emoji etc.), matching the encoder.
    out = re.sub(r"\\u([0-9a-fA-F]{4})|\\U([0-9a-fA-F]{8})",
                 lambda m: chr(int(m.group(1) or m.group(2), 16)), s)
    return out if out != s else None


def _base64(text: str):
    s = text.strip().rstrip("=")
    if len(s) < 4 or not re.fullmatch(r"[A-Za-z0-9+/]+", s):
        return None
    try:
        return _printable(base64.b64decode(s + "=" * (-len(s) % 4)))
    except (binascii.Error, ValueError):
        return None


def _base64url(text: str):
    s = text.strip().rstrip("=")
    # require a url-safe marker so it is distinct from standard Base64
    if len(s) < 4 or not re.fullmatch(r"[A-Za-z0-9_-]+", s) or not ("-" in s or "_" in s):
        return None
    try:
        return _printable(base64.urlsafe_b64decode(s + "=" * (-len(s) % 4)))
    except (binascii.Error, ValueError):
        return None


def _hex(text: str):
    s = re.sub(r"[\s:]", "", text.strip())
    if len(s) < 4 or len(s) % 2 or not re.fullmatch(r"[0-9a-fA-F]+", s):
        return None
    try:
        return _printable(binascii.unhexlify(s))
    except binascii.Error:
        return None


def _octal(text: str):
    s = text.strip()
    if not re.fullmatch(r"(\\[0-7]{1,3})+", s):
        return None
    try:
        return _printable(bytes(int(o, 8) for o in re.findall(r"\\([0-7]{1,3})", s)))
    except ValueError:
        return None


def _binary(text: str):
    bits = re.sub(r"\s+", "", text.strip())
    if len(bits) < 8 or len(bits) % 8 or not re.fullmatch(r"[01]+", bits):
        return None
    return _printable(bytes(int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)))


def _charcode(text: str):
    s = text.strip()
    if not re.fullmatch(r"\d{1,7}([,\s]+\d{1,7})+", s):
        return None
    try:
        return _printable(bytes(int(n) for n in re.split(r"[,\s]+", s)))
    except ValueError:
        return None


def _gzip_b64(text: str):
    s = text.strip().rstrip("=")
    if len(s) < 4 or not re.fullmatch(r"[A-Za-z0-9+/]+", s):
        return None
    try:
        return _printable(gzip.decompress(base64.b64decode(s + "=" * (-len(s) % 4))))
    except (binascii.Error, OSError, ValueError, EOFError):
        return None


def _rot13(text: str):
    if not re.search(r"[A-Za-z]", text):
        return None
    out = codecs.encode(text, "rot_13")
    return out if out != text else None


_DECODERS = [
    ("URL", _url),
    ("HTML entities", _html),
    ("Unicode escape", _unicode),
    ("Base64", _base64),
    ("Base64url", _base64url),
    ("Hex", _hex),
    ("Octal", _octal),
    ("Binary", _binary),
    ("Decimal charcode", _charcode),
    ("Gzip+Base64", _gzip_b64),
    ("ROT13", _rot13),
]


def decode_all(text: str) -> list[tuple[str, str]]:
    """Every decoding that produces readable, different output, as (label, value)."""
    out = []
    for label, fn in _DECODERS:
        try:
            got = fn(text)
        except Exception:  # noqa: BLE001 -- a bad guess for one codec must not stop the rest
            got = None
        if got is not None and got != text:
            out.append((label, got))
    return out


def attack(web):
    text = kit.option(properties, "STRING", "Enter the string to decode")
    if not text:
        kit.bad("No string given; set STRING or run interactively.")
        return
    kit.info("Trying common decodings...")
    results = decode_all(text)
    if not results:
        kit.bad("No candidate decoding produced readable text.")
        return
    kit.good(f"{len(results)} candidate decoding(s):")
    for label, value in results:
        kit.found(label, value)
