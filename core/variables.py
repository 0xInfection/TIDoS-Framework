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
└──╼ VainlyStrain
"""

import os, multiprocessing

global modir
global sploidir
global aidir
global pasdir
global acdir
global vlndir
global scadir
global infdir
global postdir
global phpsploit

global ai
global op
global oa
global od
global sc
global sc1
global sc2
global sp
global vam
global vao
global vas
global po

global dlist
global interface

version = "2.0"
r_version = ""
# Read relative to this file (not the cwd): variables is imported before the
# console chdir's to the repo root, e.g. via the installed `tidos` command.
_versionfile = os.path.join(os.path.dirname(os.path.abspath(__file__)), "doc", "version")
try:
    with open(_versionfile, "r") as versionfile:
        r_version = versionfile.read().strip()
except OSError:
    r_version = version
e_version = r_version + "#lsp"
module = ""
targets = []
processes = multiprocessing.cpu_count()
interface = "wlp4s0"
tor = False
initip = ""
# ANSI colour output; honours the NO_COLOR convention (and TIDOS_NO_COLOUR).
# The CLI --no-colours flag and the console `colour` command toggle it too.
colour = not (os.environ.get("NO_COLOR") or os.environ.get("TIDOS_NO_COLOUR"))

modir =os.path.dirname(os.path.realpath(__file__)) + "/../modules/"
sploidir = os.path.dirname(os.path.realpath(__file__)) + "/../modules/SploitLoot/"
scadir = os.path.dirname(os.path.realpath(__file__)) + "/../modules/ScanningEnumeration/"
pasdir = os.path.dirname(os.path.realpath(__file__)) + "/../modules/OSINTFootprinting/PassiveRecon/"
acdir = os.path.dirname(os.path.realpath(__file__)) + "/../modules/OSINTFootprinting/ActiveRecon/"
infdir = os.path.dirname(os.path.realpath(__file__)) + "/../modules/OSINTFootprinting/InfoDisclose/"
vlndir = os.path.dirname(os.path.realpath(__file__)) + "/../modules/VlnAnalysis/"
aidir = os.path.dirname(os.path.realpath(__file__)) + "/../modules/Aid/"
postdir = os.path.dirname(os.path.realpath(__file__)) + "/../modules/PostSploit/"
phpsploit = os.path.dirname(os.path.realpath(__file__)) + "/../../phpsploit/phpsploit"

ai = "modules.Aid."
op = "modules.OSINTFootprinting.PassiveRecon."
oa = "modules.OSINTFootprinting.ActiveRecon."
od = "modules.OSINTFootprinting.InfoDisclose."
sc = "modules.ScanningEnumeration."
sc1 = "modules.ScanningEnumeration.0x01-PortScanning."
sc2 = "modules.ScanningEnumeration.0x02-WebCrawling."
sp = "modules.SploitLoot."
vam = "modules.VlnAnalysis.Misconfig."
vao = "modules.VlnAnalysis.Other."
vas = "modules.VlnAnalysis.Severe."
po = "modules.PostSploit."

dlist = [ai, op, oa, od, po, sc, sc1, sc2, sp, vam, vao, vas]


database = './core/database/tidos.db'
# results DB is per-installation (never tracked in git); create it empty on first run
if not os.path.exists(database):
    try:
        open(database, "a").close()
    except OSError:
        pass
count = 0
upd = False
