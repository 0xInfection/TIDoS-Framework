#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
#-:-:-:-:-:-:-:-:-:-:-:-:#
#    TIDoS Framework     #
#-:-:-:-:-:-:-:-:-:-:-:-:#

# This module requires TIDoS Framework
# https://github.com/0xInfection/TIDoS-Framework

"""Assert a freshly built wheel ships every module package.

setuptools' find_packages() silently drops any package directory without an
__init__.py, so a missing __init__.py means a built wheel (pip install . /
pip install git+...) ships without those modules even though an editable
install works. This guards that regression. Run after building a wheel into
/tmp/wh (see Dockerfile.test / CI):

    pip wheel --no-deps -q . -w /tmp/wh && python3 tests/check_wheel.py
"""
import glob
import sys
import zipfile

REQUIRED = [
    "modules/PostSploit/__init__.py",
    "modules/PostSploit/revshell.py",
    "modules/PostSploit/shellcraft.py",
    "modules/VlnAnalysis/Other/__init__.py",
]


def main(wheel_dir: str = "/tmp/wh") -> int:
    wheels = glob.glob(f"{wheel_dir}/*.whl")
    if not wheels:
        print(f" [-] No wheel found in {wheel_dir}")
        return 1
    names = set(zipfile.ZipFile(wheels[0]).namelist())
    missing = [f for f in REQUIRED if f not in names]
    if missing:
        print(" [-] Wheel is missing module files: " + ", ".join(missing))
        return 1
    count = len([n for n in names if n.startswith("modules/") and n.endswith(".py")])
    print(f" [+] Wheel OK: {count} module files, all required packages present.")
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
