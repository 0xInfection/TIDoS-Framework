#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
#-:-:-:-:-:-:-:-:-:-:-:-:#
#    TIDoS Framework     #
#-:-:-:-:-:-:-:-:-:-:-:-:#

# This module requires TIDoS Framework
# https://github.com/0xInfection/TIDoS-Framework

"""
Port-scanning helpers shared by the port scanner modules.

    parse_ports("22,80,8000-8100") -> [22, 80, 8000, ...]
    connect_scan(ip, ports)        -> open ports (concurrent TCP connect)
    report(rows)                   -> boxed PORT / STATE / SERVICE table

Connect scans need no privileges. Raw-packet scans (SYN/FIN/XMAS...) live in
their own modules and can reuse parse_ports(), service() and report().
"""

from __future__ import annotations

import socket
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Iterable

import core.variables as variables
from core.Core.colors import C, P, color
from core.methods import modkit as kit

COMMON_PORTS = [20, 21, 22, 23, 25, 53, 67, 68, 69, 80, 109, 110, 111, 123, 137, 143, 156,
                161, 162, 179, 389, 443, 445, 512, 513, 546, 547, 636, 993, 995, 1099,
                2049, 2121, 3306, 5432, 5900, 6000, 6667, 8080, 8180, 8443, 10000]
TIMEOUT = 1.0


def parse_ports(spec: str) -> list[int]:
    """'22,80,8000-8010' -> sorted unique ports; invalid chunks are skipped."""
    ports = set()
    for chunk in spec.replace(" ", "").split(","):
        if not chunk:
            continue
        try:
            lo, _, hi = chunk.partition("-")
            ports.update(range(int(lo), int(hi or lo) + 1))
        except ValueError:
            kit.warn(f"Ignoring invalid port spec '{chunk}'")
    return sorted(p for p in ports if 0 < p < 65536)


def ports_option(properties: dict, key: str = "PORTS",
                 default: Iterable[int] = COMMON_PORTS) -> list[int]:
    """Resolve a PORTS-style option; empty means `default`."""
    spec = kit.option(properties, key, "Ports to scan (e.g. 22,80,8000-8100; enter for common ports)", "")
    return parse_ports(spec) if spec else list(default)


def resolve_ip(target) -> str:
    """IPv4 of the target, or '' after printing why not."""
    ip = kit.resolve(target)
    if not ip:
        kit.bad(f"Cannot resolve {kit.host(target)}.")
    return ip


def is_open(ip: str, port: int, timeout: float = TIMEOUT) -> bool:
    try:
        with socket.create_connection((ip, port), timeout=timeout):
            return True
    except OSError:
        return False


def connect_scan(ip: str, ports: list[int], timeout: float = TIMEOUT) -> list[int]:
    """Concurrent TCP connect scan; returns the open ports in order."""
    if not ports:
        return []
    workers = max(1, min(variables.processes * 4, len(ports), 256))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        states = pool.map(lambda p: is_open(ip, p, timeout), ports)
        return [p for p, up in zip(ports, states) if up]


def service(port: int, proto: str = "tcp") -> str:
    try:
        return socket.getservbyport(port, proto)
    except OSError:
        return "unknown"


# Cleartext HTTP ports -- we send a HEAD here to read the Server header. TLS
# ports (443, 8443, ...) are intentionally excluded: a plaintext probe gets no
# banner, and their certificate is covered by the sslcert module.
HTTP_PORTS = {80, 81, 591, 2080, 2480, 3080, 4080, 5080, 7001, 8000, 8008,
              8080, 8081, 8088, 8180, 8280, 8888, 9080, 10000}


def _parse_banner(data: bytes, http: bool) -> str:
    """One readable line from a raw banner: the Server header for HTTP, else the
    service's greeting (SSH/FTP/SMTP/... announce themselves on connect)."""
    text = data.decode("latin-1", "replace")
    if http:
        for line in text.splitlines():
            if line.lower().startswith("server:"):
                return line.split(":", 1)[1].strip()
        first = text.splitlines()[0].strip() if text.strip() else ""
        return first if first.startswith("HTTP") else ""
    for line in text.splitlines():
        clean = "".join(c for c in line if c.isprintable()).strip()
        if clean:
            return clean[:120]
    return ""


def banner(ip: str, port: int, timeout: float = 2.0) -> str:
    """Best-effort service banner from an open port ('' when none is offered)."""
    http = port in HTTP_PORTS
    try:
        with socket.create_connection((ip, port), timeout=timeout) as s:
            s.settimeout(timeout)
            if http:
                try:
                    s.sendall(f"HEAD / HTTP/1.0\r\nHost: {ip}\r\n\r\n".encode())
                except OSError:
                    return ""
            try:
                data = s.recv(512)
            except OSError:
                return ""
    except OSError:
        return ""
    return _parse_banner(data, http)


def grab_banners(ip: str, ports: list[int]) -> dict[int, str]:
    """Concurrently grab banners for the given open ports; only non-empty kept."""
    if not ports:
        return {}
    with ThreadPoolExecutor(max_workers=max(1, min(len(ports), 16))) as pool:
        return {p: b for p, b in pool.map(lambda p: (p, banner(ip, p)), ports) if b}


def warn_tor() -> None:
    if variables.tor:
        kit.warn("Port scans connect directly (not via the SOCKS proxy) and do NOT go through Tor.")


def report(rows: Iterable[tuple[int, str]]) -> None:
    """Print (port, state) rows as a table with service names."""
    rows = list(rows)
    if not rows:
        return
    line = f"{P}    +--------+---------------+------------------+{color.END}"
    print(line)
    print(f"{P}    |{C}  PORT  {P}|{C}     STATE     {P}|{C}  SERVICE         {P}|{color.END}")
    print(line)
    for port, state in rows:
        print(f"{P}    |{C} {port:>6} {P}|{C} {state:^13.13} {P}|{C}  {service(port):<16.16}{P}|{color.END}")
    print(line)


def run(web, properties: dict, section: tuple, lvl2: str) -> list:
    """Full connect-scan module flow: options, resolve, scan, report, record."""
    host = kit.host(web)
    ports = ports_option(properties)
    if not ports:
        kit.bad("No valid ports to scan.")
        return []
    warn_tor()
    ip = resolve_ip(web)
    if not ip:
        return []

    kit.info(f"Scanning {len(ports)} ports on {host} ({ip})...")
    start = time.time()
    try:
        open_ports = connect_scan(ip, ports)
    except KeyboardInterrupt:
        kit.bad("Scan interrupted by user.")
        return []
    elapsed = time.time() - start

    record = kit.Recorder(web, section, lvl2)
    if open_ports:
        kit.good(f"{len(open_ports)} port(s) open")
        print()
        report((p, "OPEN") for p in open_ports)
        kit.info("Grabbing service banners from the open ports...")
        banners = grab_banners(ip, open_ports)
        if banners:
            kit.good(f"Identified {len(banners)} service banner(s):")
            for p in sorted(banners):
                kit.bullet(f"{p}/{service(p)}: {banners[p]}")
        else:
            kit.info("No service banners were offered.")
        record([f"Open ports: {open_ports}"]
               + [f"{p}/{service(p)}: {banners[p]}" for p in sorted(banners)])
    else:
        kit.bad("No open ports found!")
        record("No open ports found.")
    if len(ports) > len(open_ports):
        kit.info(f"{len(ports) - len(open_ports)} closed ports not shown")
    kit.good(f"Host {host} scanned in {elapsed:.2f} seconds")
    return open_ports
