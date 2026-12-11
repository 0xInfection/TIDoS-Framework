#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
#-:-:-:-:-:-:-:-:-:-:-:-:#
#    TIDoS Framework     #
#-:-:-:-:-:-:-:-:-:-:-:-:#

# This module requires TIDoS Framework
# https://github.com/0xInfection/TIDoS-Framework

"""
Server-side template injection detection engine.

Each template language has a distinctive way of writing an expression that
the server evaluates. We inject an arithmetic expression of two random
numbers and look for the *product* in the response (proof the server
evaluated it), while the literal payload must be absent (proof it was not
merely reflected). A second, different pair confirms the hit is not a
coincidence, and a follow-up probe fingerprints the engine where it can.
"""

from __future__ import annotations

import random

from core.methods import inject

# (expression syntax with two %d slots, the engines that use it)
SYNTAXES = [
    ("{{%d*%d}}", "Jinja2 / Twig / Nunjucks / Tornado"),
    ("${%d*%d}", "FreeMarker / Mako / JSP-EL / Thymeleaf"),
    ("#{%d*%d}", "Ruby (Slim/Haml) / JSF EL"),
    ("<%%= %d*%d %%>", "ERB / EJS"),
    ("@(%d*%d)", "Razor"),
    ("{%d*%d}", "Smarty"),
]


def _pair() -> tuple[int, int]:
    """Two numbers whose product is a distinctive 4-digit value."""
    return random.randint(90, 99), random.randint(90, 99)


def _evaluated(body: str, payload: str, product: str) -> bool:
    """The engine computed the expression: the product appears somewhere other
    than inside a verbatim echo of the payload. We blank out any raw reflections
    of the payload first (braces aren't HTML-escaped, so a page that BOTH
    evaluates the expression AND reflects the literal -- very common -- would
    otherwise be missed). A chance match is ruled out by the second-pair
    confirmation in make_check, not by requiring the payload to be absent."""
    return bool(body) and product in body.replace(payload, " ")


def fingerprint(session, point, syntax: str, default: str) -> str:
    """Narrow a `{{...}}` hit to Jinja2 vs Twig with the string-multiply trick:
    Jinja2 repeats the string ('7'*7 -> 7777777), Twig coerces to 49."""
    if syntax != "{{%d*%d}}":
        return default
    body = inject.text(point.send(session, "{{7*'7'}}"))
    if "7777777" in body:
        return "Jinja2 / Nunjucks"
    if "49" in body:
        return "Twig"
    return default


def make_check(session):
    def check(point):
        for syntax, engines in SYNTAXES:
            a, b = _pair()
            payload = syntax % (a, b)
            body = inject.text(point.send(session, payload))
            if not _evaluated(body, payload, str(a * b)):
                continue
            # confirm with a different product so a chance match cannot pass
            c, d = _pair()
            while c * d == a * b:
                c, d = _pair()
            payload2 = syntax % (c, d)
            body2 = inject.text(point.send(session, payload2))
            if not _evaluated(body2, payload2, str(c * d)):
                continue
            engine = fingerprint(session, point, syntax, engines)
            return [inject.Finding(
                point, payload, kind="Server-Side Template Injection (confirmed)",
                evidence=f"{payload} evaluated to {a * b}; engine: {engine}")]
        return []
    return check
