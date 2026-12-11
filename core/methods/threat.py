#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
#-:-:-:-:-:-:-:-:-:-:-:-:#
#    TIDoS Framework     #
#-:-:-:-:-:-:-:-:-:-:-:-:#

# This module requires TIDoS Framework
# https://github.com/0xInfection/TIDoS-Framework

from core.variables import database

class Target:
    def __init__(self,name,ip):
        self.name = name
        self.description = ''
        self.ip = ip
        self.port = ''
        self.lvl = 0
        self.last_lvl=0
        self.database = database
        self.usernames=[]
        self.emails=[]
        self.website = ''
        self.urluser = ''
        self.urlpasswd = ''
        self.fullurl = ''

    def __iter__(self):
        for attr, value in self.__dict__.items():
            yield attr, value 
