#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
#-:-:-:-:-:-:-:-:-:-:-:-:#
#    TIDoS Framework     #
#-:-:-:-:-:-:-:-:-:-:-:-:#

# This module requires TIDoS Framework
# https://github.com/0xInfection/TIDoS-Framework

"""
NoSQL injection detection engine (MongoDB / JavaScript $where style).

Two independent signals, reusing the shared webinj machinery:

  * error-based  -- a quote/brace that unbalances a server-side JS/Mongo
                    string makes a database or JavaScript error appear that
                    the original and a random value do not produce.
  * boolean      -- a string-breakout tautology ('|| 1==1) reproduces the
                    original page while its false twin ('|| 1==2) does not,
                    on a stable page whose output depends on the parameter.
"""

from __future__ import annotations

from core.methods import webinj

# database / JS errors that leak when a NoSQL string is broken
ERRORS = [
    # "errmsg" was dropped: it's a generic JSON field name many non-Mongo APIs
    # emit on bad input, which would mislabel them as a *confirmed* NoSQLi hit.
    ("MongoDB", r"Mongo(?:Error|ServerError|NetworkError|ServerSelectionError)|BSONError|E11000|"
                r"\$where|unterminated string literal"),
    ("Mongoose", r"CastError|ValidatorError|ValidationError"),
    ("JavaScript", r"SyntaxError:|ReferenceError:|TypeError: .* is not a function|Unexpected token"),
]
COMPILED = webinj.compile_signatures(ERRORS)

# value-context payloads that break a JS/Mongo string (appended to the value)
PAYLOADS = ["'", '"', "';", "\";", "\\", "' || '1'=='1", "'||1||'", "\"||1||\"", "'}"]

# ({v} = original value) boolean breakout pairs: TRUE reproduces the page, FALSE does not
PAIRS = [
    ("{v}' || '1'=='1", "{v}' || '1'=='2"),
    ("{v}\" || \"1\"==\"1", "{v}\" || \"1\"==\"2"),
    ("{v}' || true || '", "{v}' && false && '"),
]


def make_check(session):
    def check(point):
        return webinj.syntax_check(point, session, COMPILED, PAYLOADS, PAIRS, "NoSQL injection")
    return check
