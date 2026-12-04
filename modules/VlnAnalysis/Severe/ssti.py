#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
#-:-:-:-:-:-:-:-:-:-:-:-:#
#    TIDoS Framework     #
#-:-:-:-:-:-:-:-:-:-:-:-:#

# This module requires TIDoS Framework
# https://github.com/0xInfection/TIDoS-Framework

"""Server-side template injection scanner."""

from core.methods import inject
from core.methods import modkit as kit
from core.methods import ssti as engine
from core.methods import webinj
from core.methods.print import pvln

info = ("Looks for server-side template injection: injects an arithmetic expression in each "
        "template syntax ({{..}}, ${..}, #{..}, <%= .. %>, @(..), {..}) into every parameter "
        "(PARAM, or the ones found by crawling) and reports the ones the server evaluates -- the "
        "product comes back while the literal payload does not. A second, different expression "
        "confirms each hit, and the template engine is fingerprinted where possible "
        "(Jinja2/Twig/FreeMarker/Velocity/ERB/Razor/Smarty...).")
searchinfo = "Template Injection (SSTI)"
properties = {
    **inject.OPTIONS,
    **webinj.COOKIE_OPTION,
}


def ssti(target):
    pvln("template !njection")
    points = inject.discover(target, properties)
    if not points:
        return
    session = webinj.session(properties)
    findings = inject.scan(points, engine.make_check(session))
    inject.report(findings, kit.Recorder(target, kit.CRITICAL, "ssti"),
                  clean="No server-side template injection found.")


def attack(target):
    ssti(target)
