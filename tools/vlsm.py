#!/usr/bin/env python3
"""VLSM planner: carve the smallest fitting subnet for each segment out of one block.

Usage:
    python3 tools/vlsm.py                      # plan for this lab, Markdown table
    python3 tools/vlsm.py --json               # machine readable
    python3 tools/vlsm.py --block 172.16.0.0/22 --need "Sales:120" --need "IT:25"

Segments are allocated largest first, which is the standard way to avoid
fragmenting the address space.
"""

from __future__ import annotations

import argparse
import ipaddress
import json
import math

# name, VLAN, hosts needed, description
LAB_SEGMENTS = [
    ("HQ-Staff", 10, 200, "HQ employee workstations (DHCP)"),
    ("BR-Staff", 50, 100, "Branch employee workstations (DHCP via relay)"),
    ("HQ-Guest", 30, 50, "Guest Wi-Fi, internet only (ACL)"),
    ("HQ-Servers", 20, 20, "DNS/DHCP, intranet web"),
    ("Mgmt", 99, 10, "Switch and router management"),
    ("VPN-Transit", None, 2, "WireGuard site to site tunnel (OSPF area 0)"),
]


def prefix_for(hosts: int) -> int:
    # +2 for network and broadcast addresses
    return 32 - math.ceil(math.log2(hosts + 2))


def plan(block: str, segments) -> list[dict]:
    net = ipaddress.ip_network(block)
    cursor = int(net.network_address)
    out = []
    for name, vlan, hosts, desc in sorted(segments, key=lambda s: -s[2]):
        p = prefix_for(hosts)
        size = 2 ** (32 - p)
        cursor = math.ceil(cursor / size) * size  # align to subnet boundary
        sub = ipaddress.ip_network((cursor, p))
        if not sub.subnet_of(net):
            raise SystemExit(f"{block} is too small: cannot fit {name} ({hosts} hosts)")
        usable = list(sub.hosts())
        out.append({
            "segment": name, "vlan": vlan, "needed": hosts, "subnet": str(sub),
            "mask": str(sub.netmask), "usable": len(usable),
            "gateway": str(usable[0]), "first": str(usable[1]) if len(usable) > 1 else str(usable[0]),
            "last": str(usable[-1]), "broadcast": str(sub.broadcast_address),
            "waste_pct": round(100 * (len(usable) - hosts) / len(usable), 1), "description": desc,
        })
        cursor += size
    free = ipaddress.ip_network(block).num_addresses - (cursor - int(net.network_address))
    out.append({"segment": "(free for growth)", "free_addresses": free,
                "from": str(ipaddress.ip_address(cursor)), "to": str(net.broadcast_address)})
    return out


def markdown(rows: list[dict], block: str) -> str:
    lines = [f"VLSM plan for `{block}`", "",
             "| Segment | VLAN | Hosts needed | Subnet | Mask | Usable | Gateway | Range | Broadcast |",
             "|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        if "free_addresses" in r:
            lines.append(f"| {r['segment']} | | | {r['from']} to {r['to']} | | {r['free_addresses']} addresses | | | |")
            continue
        lines.append(f"| {r['segment']} | {r['vlan'] or '-'} | {r['needed']} | `{r['subnet']}` | {r['mask']} | "
                     f"{r['usable']} | {r['gateway']} | {r['first']} to {r['last']} | {r['broadcast']} |")
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--block", default="10.10.0.0/22")
    ap.add_argument("--need", action="append", help="NAME:HOSTS (repeatable); default is this lab's segments")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    segs = [(n, None, int(h), "") for n, h in (x.split(":") for x in a.need)] if a.need else LAB_SEGMENTS
    rows = plan(a.block, segs)
    print(json.dumps(rows, indent=2) if a.json else markdown(rows, a.block))


if __name__ == "__main__":
    main()
