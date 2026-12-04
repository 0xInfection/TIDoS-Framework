#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
#-:-:-:-:-:-:-:-:-:-:-:-:#
#    TIDoS Framework     #
#-:-:-:-:-:-:-:-:-:-:-:-:#

# This module requires TIDoS Framework
# https://github.com/0xInfection/TIDoS-Framework

"""SSN Hunter -- information disclosure."""

import re

from core.methods import harvest
from core.methods import modkit as kit
from core.methods.print import pleak
from files.signaturedb.infodisc_signatures import (SOCIAL_SECURITY_CONTEXT_SIGNATURE,
                                                   SOCIAL_SECURITY_SIGNATURE)

info = ("Finds US social security numbers disclosed in the target's pages. A match is "
        "reported only with social-security wording nearby, since NNN-NN-NNNN is also a "
        "common shape for part numbers, date ranges and other ID codes.")
searchinfo = "SSN Hunter"
properties = {
    "CRAWL": ["Also scan same-host pages linked from the target (y/n)", ""],
    **kit.AUTH_OPTIONS,
}

PATTERN = re.compile(SOCIAL_SECURITY_SIGNATURE)
CONTEXT = re.compile(SOCIAL_SECURITY_CONTEXT_SIGNATURE)
CONTEXT_WINDOW = 80  # chars either side of a candidate


def extract(body):
    for m in PATTERN.finditer(body):
        window = body[max(0, m.start() - CONTEXT_WINDOW):m.end() + CONTEXT_WINDOW]
        if CONTEXT.search(window):
            yield m.group(0)


def ssn(web):
    pleak("ssn disclosure")
    return harvest.run(web, properties, noun="social security numbers", lvl2="ssn", extract=extract)


def attack(web):
    ssn(web)
