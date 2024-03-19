# Troubleshooting runbook

Six faults an L1 network or SOC monitoring analyst meets every week. For each one: the symptom users report, the commands used to narrow it down (bottom up through the OSI layers), the root cause and the fix.

```bash
python3 labctl.py fault list
python3 labctl.py fault 3 inject
python3 labctl.py fault 3 diagnose
python3 labctl.py fault 3 fix
python3 labctl.py runbook   # all six, recorded to docs/transcripts/
```

| # | Fault | Layer | Key command |
|---|---|---|---|
| 1 | Wrong default gateway on a workstation | 3 (routing, host) | `ip route`, `arping` |
| 2 | DHCP relay agent stopped on the HQ router | 7 (DHCP) | `dhclient -v`, `pgrep dhcrelay` |
| 3 | DNS service down | 7 (DNS) | `dig`, `nc -zu 53` |
| 4 | Firewall rule blocks HTTP to the intranet | 4 (firewall) | `nc -zv`, `iptables -L -v` |
| 5 | Wrong OSPF network statement at the branch | 3 (OSPF) | `show ip route ospf` |
| 6 | Site to site VPN tunnel down | 3 (VPN tunnel) | `traceroute`, `wg show` |

## Fault 1: Wrong default gateway on a workstation

**Symptom:** pc-hq1 can reach other PCs on its VLAN but nothing outside it (intranet, internet).

**Diagnose**

```bash
pc-hq1# curl -s -m3 http://intranet.corp.lab || echo 'curl: no response (timed out)'
pc-hq1# ping -c2 -W1 10.10.0.1
pc-hq1# ip route
pc-hq1# arping -c2 -w2 -I eth0 10.10.0.99 || echo 'no ARP reply: 10.10.0.99 does not exist'
```

**Root cause:** The default route points at 10.10.0.99, an address nobody owns, so every off-subnet packet is sent to a dead next hop. The real gateway (10.10.0.1, from DHCP option 3) answers ping, which proves layer 2 and the router are fine.

**Fix**

```bash
pc-hq1# ip route replace default via 10.10.0.1
```

**Confirm**

```bash
pc-hq1# ip route | head -1
pc-hq1# curl -s -m3 http://intranet.corp.lab
```

## Fault 2: DHCP relay agent stopped on the HQ router

**Symptom:** New guests get no IP address; existing leases keep working until they expire.

**Diagnose**

```bash
pc-guest# dhclient -r eth0; timeout 12 dhclient -1 -v eth0 2>&1 | grep -E 'DHCP|No' ; ip -4 addr show eth0 | grep inet || echo 'eth0: no IPv4 address'
r-hq# pgrep -a dhcrelay || echo 'dhcrelay: not running'
dns01# grep -c DHCPDISCOVER /var/log/dnsmasq.log; tail -n 3 /var/log/dnsmasq.log | grep -i dhcp || echo 'no new DHCP requests reached the server'
```

**Root cause:** The guest VLAN has no DHCP server of its own; broadcasts must be relayed by r-hq (like `ip helper-address`). With dhcrelay stopped the DISCOVER broadcasts never leave the VLAN, so dns01 never sees them.

**Fix**

```bash
r-hq# $(cat /tmp/relay.cmd) && pgrep -a dhcrelay
```

**Confirm**

```bash
pc-guest# timeout 12 dhclient -1 -v eth0 2>&1 | grep -E 'DHCP(OFFER|ACK|REQUEST)|bound'; ip -4 -o addr show eth0 | awk '{print $4}'
```

## Fault 3: DNS service down

**Symptom:** Users report 'the intranet is down', but it still works by IP address.

**Diagnose**

```bash
pc-hq1# curl -s -m4 http://intranet.corp.lab || echo 'curl: (6) Could not resolve host: intranet.corp.lab'
pc-hq1# curl -s -m4 http://10.10.1.195
pc-hq1# dig +time=2 +tries=1 intranet.corp.lab | grep -E 'status|timed out|connection' || true
pc-hq1# ping -c1 -W1 10.10.1.194 | tail -2
pc-hq1# nc -zvu -w2 10.10.1.194 53 2>&1; nmap -sU -p53 10.10.1.194 2>/dev/null | grep 53/
```

**Root cause:** The server is up (ping replies) and the web server works by IP, so the network path is fine. UDP/53 is closed on dns01: the resolver process is down. Name resolution is the failing layer, not the network.

**Fix**

```bash
dns01# dnsmasq --conf-file=/lab/dnsmasq.conf && pgrep -a dnsmasq
```

**Confirm**

```bash
pc-hq1# dig +short intranet.corp.lab
pc-hq1# curl -s -m3 http://intranet.corp.lab
```

## Fault 4: Firewall rule blocks HTTP to the intranet

**Symptom:** After a firewall change, staff cannot open the intranet; ping to the server still works.

**Diagnose**

```bash
pc-hq1# ping -c2 -W1 10.10.1.195 | tail -2
pc-hq1# nc -zv -w3 10.10.1.195 80 2>&1 || true
pc-hq1# traceroute -n -T -p 80 -w1 -q1 -m4 10.10.1.195
r-hq# iptables -L FORWARD -v -n --line-numbers | head -6
```

**Root cause:** ICMP passes but TCP/80 times out, and the TCP traceroute dies right after the router. Rule 1 in r-hq's FORWARD chain drops TCP/80 from the staff VLAN to web01 and its packet counter is increasing.

**Fix**

```bash
r-hq# iptables -D FORWARD -s 10.10.0.0/24 -d 10.10.1.195 -p tcp --dport 80 -j DROP && iptables -L FORWARD -n --line-numbers | head -4
```

**Confirm**

```bash
pc-hq1# nc -zv -w3 10.10.1.195 80 2>&1
```

## Fault 5: Wrong OSPF network statement at the branch

**Symptom:** HQ cannot reach the branch LAN although the VPN and OSPF adjacency are up.

**Diagnose**

```bash
pc-hq1# ping -c2 -W1 <pc-br1-ip> | tail -2
r-hq# vtysh -c 'show ip ospf neighbor'
r-hq# vtysh -c 'show ip route ospf'
r-br# vtysh -c 'show running-config' | sed -n '/router ospf/,/exit/p'
```

**Root cause:** The adjacency is Full, so the tunnel and OSPF hellos work, but r-hq has no route to 10.10.1.0/25. On r-br the network statement was typed as 10.10.10.0/25, which matches no interface, so the branch LAN is never advertised.

**Fix**

```bash
r-br# vtysh -c 'conf t' -c 'router ospf' -c 'no network 10.10.10.0/25 area 0' -c 'network 10.10.1.0/25 area 0'
```

**Confirm**

```bash
r-hq# sleep 3; vtysh -c 'show ip route ospf' | grep 10.10.1.0
pc-hq1# ping -c2 -W1 <pc-br1-ip> | tail -2
```

## Fault 6: Site to site VPN tunnel down

**Symptom:** The branch has internet but cannot reach anything at HQ (intranet, DNS for corp.lab).

**Diagnose**

```bash
pc-br1# traceroute -n -w1 -q1 -m4 10.10.1.195
r-br# ip -br link show wg0; wg show wg0 2>&1 | head -3
r-hq# sleep 21; vtysh -c 'show ip ospf neighbor'
r-br# vtysh -c 'show ip route 10.10.1.192/27'
```

**Root cause:** Traffic for HQ dies at r-br. The tunnel interface wg0 is administratively down, the OSPF neighbor timed out (dead interval 20 s) and the HQ routes were withdrawn. Internet still works because it uses local NAT, not the VPN.

**Fix**

```bash
r-br# ip link set wg0 up && ip addr replace 10.10.1.242/30 dev wg0 && ip -br link show wg0
```

**Confirm**

```bash
r-hq# sleep 25; vtysh -c 'show ip ospf neighbor'
pc-br1# curl -s -m4 http://intranet.corp.lab
```
