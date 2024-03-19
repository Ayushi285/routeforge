<div align="center">

# 🌐 Enterprise Network Lab

**A two site company network you can start with one command, break on purpose, and fix**

VLSM addressing · VLANs · OSPF · WireGuard site to site VPN · central DHCP with relays · DNS · NAT/PAT · ACLs · troubleshooting runbook · Cisco IOS version for Packet Tracer

![Docker](https://img.shields.io/badge/Docker_Compose-12_nodes-2496ED?logo=docker&logoColor=white)
![FRR](https://img.shields.io/badge/FRRouting-OSPF-818cf8)
![WireGuard](https://img.shields.io/badge/WireGuard-site_to_site-88171A?logo=wireguard&logoColor=white)
![Cisco](https://img.shields.io/badge/Cisco_IOS-Packet_Tracer-1BA0D7?logo=cisco&logoColor=white)
![Checks](https://img.shields.io/badge/verification-13%2F13_passing-34d399)

<img src="docs/img/topology.png" alt="CorpLab topology" width="900">

</div>

---

## What it covers

| Skill | Where in the lab |
|---|---|
| IP addressing, subnetting, VLSM | [`tools/vlsm.py`](tools/vlsm.py) carves one /22 into 6 right sized subnets ([plan](docs/ADDRESSING.md)) |
| LAN, VLANs, switching | one broadcast domain per VLAN; 802.1Q trunk and port security in [`packet-tracer/sw-hq.ios`](packet-tracer/sw-hq.ios) |
| Routing | static default routes to the ISP, **OSPF area 0** between sites (FRRouting) |
| WAN, VPN | **WireGuard** tunnel over the simulated internet; IPsec version for Cisco |
| DHCP | one central server (dnsmasq) for all sites; **DHCP relay** on each router (`ip helper-address`) |
| DNS | internal zone `corp.lab` plus simulated public DNS |
| NAT | PAT on both edge routers; VPN traffic excluded |
| Firewall / ACL | guest VLAN may use DNS and the internet, nothing internal |
| HTTP / HTTPS | intranet web server, public HTTPS site on the simulated internet |
| Troubleshooting | 6 scripted faults with a [runbook](docs/RUNBOOK.md) |

## Addressing plan (VLSM from 10.10.0.0/22)

| Segment | VLAN | Hosts | Subnet | Gateway |
|---|---|---|---|---|
| HQ-Staff | 10 | 200 | `10.10.0.0/24` | 10.10.0.1 |
| BR-Staff | 50 | 100 | `10.10.1.0/25` | 10.10.1.1 |
| HQ-Guest | 30 | 50 | `10.10.1.128/26` | 10.10.1.129 |
| HQ-Servers | 20 | 20 | `10.10.1.192/27` | 10.10.1.193 |
| Mgmt | 99 | 10 | `10.10.1.224/28` | 10.10.1.225 |
| VPN transit | | 2 | `10.10.1.240/30` | |
| Free for growth | | | 10.10.1.244 to 10.10.3.255 | |

## Quick start

```bash
docker compose --profile build build build-node   # one Debian image for every node
docker compose up -d                               # 12 containers, about 20 s to converge
python3 labctl.py verify                           # 13 reachability and ACL checks
```

<img src="docs/img/verify.png" alt="Verification matrix, 13 of 13 passing" width="860">

OSPF learning the remote site through the tunnel:

<img src="docs/img/ospf.png" alt="show ip ospf neighbor and show ip route ospf" width="860">

## How traffic flows

```mermaid
sequenceDiagram
    participant PC as pc-br1 (Branch)
    participant RB as r-br
    participant RH as r-hq
    participant DNS as dns01 (HQ)
    participant WEB as web01 (HQ)
    PC->>RB: DHCPDISCOVER (broadcast)
    RB->>DNS: relayed unicast, giaddr 10.10.1.1 (inside WireGuard)
    DNS-->>RB: DHCPOFFER / ACK
    RB-->>PC: lease 10.10.1.20, gw 10.10.1.1, dns 10.10.1.194
    PC->>DNS: A? intranet.corp.lab (via VPN)
    DNS-->>PC: 10.10.1.195
    PC->>RB: HTTP GET
    RB->>RH: encrypted UDP 51820 over the internet
    RH->>WEB: HTTP GET
    WEB-->>PC: 200 OK
```

## Break it and fix it

```bash
python3 labctl.py fault list
python3 labctl.py fault 4 inject     # someone pushes a bad firewall rule
python3 labctl.py fault 4 diagnose   # ping works, TCP 80 times out, rule counter climbing
python3 labctl.py fault 4 fix
```

| # | Fault | What it teaches |
|---|---|---|
| 1 | Wrong default gateway | read `ip route`, prove the next hop with `arping` |
| 2 | DHCP relay stopped | why a VLAN without a DHCP server needs a helper |
| 3 | DNS service down | "the site is down" vs "the name does not resolve" |
| 4 | Firewall rule blocks HTTP | ICMP OK but TCP not: find the rule by its counters |
| 5 | Wrong OSPF network statement | adjacency Full yet the route is missing |
| 6 | VPN tunnel down | branch has internet but no HQ; OSPF dead timer |

Full steps: [docs/RUNBOOK.md](docs/RUNBOOK.md)

## Packet captures

`python3 labctl.py capture` records pcaps into [`captures/`](captures/) for Wireshark: DHCP DORA (client side and relayed with `giaddr`), DNS + TCP handshake + HTTP, TLS handshake, NAT before and after translation, the VPN encrypted on the internet vs clear inside the tunnel, OSPF hellos, and an **ARP spoofing** attack from the `attacker` node with the switch side defence (DHCP snooping, Dynamic ARP Inspection) in the Cisco configs.

## Cisco / Packet Tracer version

[`packet-tracer/`](packet-tracer/) has the same design as IOS configs: router on a stick, 802.1Q trunk with native VLAN 999, port security, OSPF, `ip helper-address`, extended ACLs, PAT with VPN exclusion, IPsec crypto map, SSH only management, DHCP snooping and DAI.

## Lessons learned while building it

- Docker "internal" networks drop any packet whose address is outside that network's own subnet, which breaks routing. The lab uses normal bridges with masquerading disabled and no route to the Docker gateway, so isolation still holds.
- ISC `dhcrelay` listens with raw (LPF) sockets and never sees DHCP replies arriving on a layer 3 tunnel. The branch uses dnsmasq in relay mode instead, which uses ordinary UDP sockets.

## Layout

```
docker-compose.yml        topology: 7 networks, 12 nodes
images/node/Dockerfile    Debian + FRR, dhcrelay, dnsmasq, nginx, WireGuard, tcpdump, nmap, dsniff
configs/scripts/          router, ISP, server and client bootstrap
configs/frr/              OSPF configs
configs/dnsmasq.conf      DNS zone + DHCP scopes
labctl.py                 verify, fault inject/diagnose/fix, runbook, captures
tools/vlsm.py             subnet planner
packet-tracer/            Cisco IOS equivalents
docs/                     runbook, addressing plan, topology, screenshots
```
