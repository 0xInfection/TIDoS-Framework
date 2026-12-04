#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
#-:-:-:-:-:-:-:-:-:-:-:-:#
#    TIDoS Framework     #
#-:-:-:-:-:-:-:-:-:-:-:-:#

# This module requires TIDoS Framework
# https://github.com/0xInfection/TIDoS-Framework

"""NoSQL (MongoDB / JavaScript $where) injection scanner."""

from core.methods import inject
from core.methods import modkit as kit
from core.methods import nosqli as engine
from core.methods import webinj
from core.methods.print import pvln

info = ("Tests every parameter (PARAM, or the ones found by crawling) for NoSQL injection in the "
        "MongoDB / JavaScript $where style: error-based (a quote or brace that unbalances a "
        "server-side JS/Mongo string surfaces a database or JavaScript error absent from the "
        "baseline) and boolean-based (a string-breakout tautology || 1==1 reproduces the page "
        "while its false twin || 1==2 does not, on a stable, parameter-sensitive page).")
searchinfo = "NoSQL Injection"
properties = {
    **inject.OPTIONS,
    **webinj.COOKIE_OPTION,
}


def nosqli(target):
    pvln("nosql !njection")
    points = inject.discover(target, properties)
    if not points:
        return
    session = webinj.session(properties)
    findings = inject.scan(points, engine.make_check(session))
    inject.report(findings, kit.Recorder(target, kit.CRITICAL, "nosqli"),
                  clean="No NoSQL injection found.")


def attack(target):
    nosqli(target)
