#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
#-:-:-:-:-:-:-:-:-:-:-:-:#
#    TIDoS Framework     #
#-:-:-:-:-:-:-:-:-:-:-:-:#

# This module requires TIDoS Framework
# https://github.com/0xInfection/TIDoS-Framework

"""
_____, ___
   '+ .;.    
    , ;.    
     . :,  
     ;'.    
      ..    
     .;.    
      .;  
       :  
       ,   
       

┌─[TIDoS]─[]
└──╼ 0xInfection
"""

import re

import core.variables as varis
from core.methods.tor import session

# Update source: the latest PUBLISHED GitHub release. Releases only -- the
# dev branch is never treated as "newer", so WIP commits don't trigger a nag.
RELEASES_API = "https://api.github.com/repos/0xInfection/TIDoS-Framework/releases/latest"


def _vnum(text):
    """A version/tag string -> ((major, minor, ...), packaging_rev), or None.

    Accepts 'v2.0.5-1', '2.0.5-1', 'v2.1', '2.0-beta2' (a pre-release suffix
    like '-beta2' is ignored; only a trailing '-<digits>' is read as the
    Debian-style packaging revision).
    """
    if not text:
        return None
    m = re.match(r"v?(\d+(?:\.\d+)*)(?:-(\d+))?(?![\w.])", text.strip())
    if not m:
        m = re.match(r"v?(\d+(?:\.\d+)*)", text.strip())
        if not m:
            return None
        return tuple(int(p) for p in m.group(1).split(".")), 0
    nums = tuple(int(p) for p in m.group(1).split("."))
    rev = int(m.group(2)) if m.group(2) else 0
    return nums, rev


def update_available(local, remote):
    """True when `remote` is a strictly newer version than `local`.

    Dotted numbers are compared left-to-right (zero-padded to equal length),
    then the packaging revision breaks a tie. Unparseable input returns False,
    so bad data or a pre-release tag never nags the user.
    """
    lo = _vnum(local)
    re_ = _vnum(remote)
    if not lo or not re_:
        return False
    ln, rn = lo[0], re_[0]
    width = max(len(ln), len(rn))
    ln = ln + (0,) * (width - len(ln))
    rn = rn + (0,) * (width - len(rn))
    if rn != ln:
        return rn > ln
    return re_[1] > lo[1]


def latest_release():
    """The latest published release tag, or '' on any error (releases only)."""
    try:
        data = session().get(RELEASES_API, timeout=5).json()
        return (data or {}).get("tag_name", "") or ""
    except Exception:
        return ""


def fetchinit(a):
    try:
        if update_available(varis.e_version.split("#")[0], latest_release()):
            varis.upd = True
    except Exception:
        pass
