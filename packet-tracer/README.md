# Packet Tracer build

The same design as the Docker lab, written as Cisco IOS for Cisco Packet Tracer (8.x).
The Docker lab is the tested version; these configs are the Cisco equivalent for practice and interviews.

| Docker lab | Packet Tracer |
|---|---|
| One Docker bridge per VLAN | 802.1Q VLANs + trunk + router on a stick (`sw-hq.ios`, `r-hq.ios`) |
| WireGuard `wg0` | IPsec crypto map + GRE `Tunnel0` for OSPF |
| `dhcrelay` / dnsmasq relay | `ip helper-address 10.10.1.194` |
| iptables `ACL_GUEST` | extended ACL `ACL_GUEST` inbound on Gi0/0.30 |
| iptables MASQUERADE | `ip nat inside source list NAT_INSIDE ... overload` |
| (not in Docker) | DHCP snooping + Dynamic ARP Inspection against ARP spoofing |

## Build steps
1. Place 2 ISR routers (R-HQ, R-BR), 1 ISP router, 1 Catalyst 2960 (SW-HQ), 1 switch at the branch, PCs and 2 servers.
2. Cable: SW-HQ Gi0/1 to R-HQ Gi0/0 (trunk), R-HQ Gi0/1 and R-BR Gi0/1 to the ISP router.
3. Paste `sw-hq.ios`, `r-hq.ios`, `r-br.ios`. ISP router: 203.0.113.1/29 and 198.51.100.1/29, no routes to private space.
4. Server-PT 10.10.1.194: enable DHCP with pools for 10.10.0.0/24 (gw .1), 10.10.1.128/26 (gw .129), 10.10.1.0/25 (gw 10.10.1.1); DNS records for intranet.corp.lab.
5. Verify: `show vlan brief`, `show interfaces trunk`, `show ip ospf neighbor`, `show crypto isakmp sa`, `show ip nat translations`, `show access-lists`.
