#!/usr/bin/env python3
"""Lab controller: verify the network, inject and fix faults, record packet captures.

    python3 labctl.py verify                 # connectivity matrix (PASS/FAIL)
    python3 labctl.py fault list
    python3 labctl.py fault 3 inject|diagnose|fix
    python3 labctl.py runbook                # run every fault end to end and record transcripts
    python3 labctl.py capture                # record DHCP, DNS, TCP/HTTP, TLS, ARP spoof, VPN pcaps

Every command and its real output is saved under docs/transcripts/ so the
runbook and screenshots show exactly what happened in the lab.
"""

from __future__ import annotations

import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).parent
TRANSCRIPTS = ROOT / "docs" / "transcripts"
CAPTURES = ROOT / "captures"


# ------------------------------------------------------------------ docker helpers

def sh(node: str, cmd: str, timeout: int = 60) -> tuple[int, str]:
    try:
        p = subprocess.run(["docker", "compose", "exec", "-T", node, "bash", "-c", cmd],
                           cwd=ROOT, capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout + p.stderr).rstrip()
    except subprocess.TimeoutExpired:
        return 124, "(command timed out)"


class Transcript:
    def __init__(self, name: str):
        self.name = name
        self.lines: list[str] = []

    def note(self, text: str) -> None:
        self.lines.append(f"## {text}")

    def run(self, node: str, cmd: str, timeout: int = 60, show: str | None = None) -> tuple[int, str]:
        rc, out = sh(node, cmd, timeout)
        self.lines.append(f"root@{node}:~# {show or cmd}")
        if out:
            self.lines.extend(out.split("\n"))
        print(f"root@{node}:~# {show or cmd}\n{out}\n")
        return rc, out

    def blank(self) -> None:
        self.lines.append("")

    def save(self) -> Path:
        TRANSCRIPTS.mkdir(parents=True, exist_ok=True)
        path = TRANSCRIPTS / f"{self.name}.txt"
        path.write_text("\n".join(self.lines).rstrip() + "\n")
        return path


def lease_ip(node: str) -> str:
    return sh(node, "ip -4 -o addr show eth0 | awk '{print $4}' | cut -d/ -f1")[1].strip()


# ------------------------------------------------------------------ verification matrix

CHECKS = [
    # (description, node, command, expect_success)
    ("HQ PC reaches its default gateway", "pc-hq1", "ping -c2 -W1 10.10.0.1", True),
    ("HQ PC resolves intranet.corp.lab", "pc-hq1", "dig +short +time=2 +tries=1 intranet.corp.lab | grep -q 10.10.1.195", True),
    ("HQ PC opens the intranet (HTTP)", "pc-hq1", "curl -s -m4 http://intranet.corp.lab | grep -q Intranet", True),
    ("HQ PC reaches the internet via NAT (HTTPS)", "pc-hq1", "curl -sk -m4 https://www.example.com | grep -q Example", True),
    ("Branch PC got a lease relayed over the VPN", "pc-br1", "ip -4 addr show eth0 | grep -q 'inet 10.10.1.'", True),
    ("Branch PC opens the HQ intranet over the VPN", "pc-br1", "curl -s -m4 http://intranet.corp.lab | grep -q Intranet", True),
    ("Branch PC reaches the internet via local NAT", "pc-br1", "curl -s -m4 http://www.example.com | grep -q Example", True),
    ("HQ PC pings Branch PC (OSPF route)", "pc-hq1", "ping -c2 -W1 $(getent hosts pc-br1 >/dev/null; echo {br})", True),
    ("Guest uses DNS (allowed by ACL)", "pc-guest", "dig +short +time=2 +tries=1 www.example.com | grep -q 192.0.2.10", True),
    ("Guest reaches the internet", "pc-guest", "curl -s -m4 http://www.example.com | grep -q Example", True),
    ("Guest blocked from intranet (ACL)", "pc-guest", "curl -s -m3 http://10.10.1.195", False),
    ("Guest blocked from HQ staff VLAN (ACL)", "pc-guest", "ping -c1 -W1 10.10.0.1 >/dev/null && ping -c1 -W1 {hq}", False),
    ("OSPF adjacency HQ <-> Branch is Full", "r-hq", "vtysh -c 'show ip ospf neighbor' | grep -q Full", True),
]


def verify(record: str | None = "verify") -> bool:
    br, hq = lease_ip("pc-br1"), lease_ip("pc-hq1")
    rows, ok_all = [], True
    for desc, node, cmd, expect in CHECKS:
        rc, _ = sh(node, cmd.format(br=br, hq=hq), timeout=20)
        passed = (rc == 0) == expect
        ok_all &= passed
        rows.append((desc, node, "ALLOWED" if rc == 0 else "BLOCKED" if not expect else "FAILED",
                     "PASS" if passed else "FAIL"))
    width = max(len(r[0]) for r in rows)
    out = [f"{'Check':<{width}}  {'From':<9} {'Result':<8} Verdict", "-" * (width + 30)]
    out += [f"{d:<{width}}  {n:<9} {r:<8} {v}" for d, n, r, v in rows]
    out.append(f"\n{sum(r[3] == 'PASS' for r in rows)}/{len(rows)} checks passed")
    text = "\n".join(out)
    print(text)
    if record:
        TRANSCRIPTS.mkdir(parents=True, exist_ok=True)
        (TRANSCRIPTS / f"{record}.txt").write_text("$ python3 labctl.py verify\n" + text + "\n")
    return ok_all


# ------------------------------------------------------------------ faults

@dataclass
class Fault:
    id: int
    title: str
    symptom: str
    inject: list[tuple[str, str]]
    diagnose: list[tuple[str, str]]
    cause: str
    fix: list[tuple[str, str]]
    confirm: list[tuple[str, str]] = field(default_factory=list)


RELAY = "$(cat /tmp/relay.cmd)"

FAULTS = [
    Fault(1, "Wrong default gateway on a workstation",
          "pc-hq1 can reach other PCs on its VLAN but nothing outside it (intranet, internet).",
          [("pc-hq1", "ip route replace default via 10.10.0.99")],
          [("pc-hq1", "curl -s -m3 http://intranet.corp.lab || echo 'curl: no response (timed out)'"),
           ("pc-hq1", "ping -c2 -W1 10.10.0.1"),
           ("pc-hq1", "ip route"),
           ("pc-hq1", "arping -c2 -w2 -I eth0 10.10.0.99 || echo 'no ARP reply: 10.10.0.99 does not exist'")],
          "The default route points at 10.10.0.99, an address nobody owns, so every off-subnet packet is sent to a dead next hop. "
          "The real gateway (10.10.0.1, from DHCP option 3) answers ping, which proves layer 2 and the router are fine.",
          [("pc-hq1", "ip route replace default via 10.10.0.1")],
          [("pc-hq1", "ip route | head -1"), ("pc-hq1", "curl -s -m3 http://intranet.corp.lab")]),

    Fault(2, "DHCP relay agent stopped on the HQ router",
          "New guests get no IP address; existing leases keep working until they expire.",
          [("r-hq", "pkill dhcrelay")],
          [("pc-guest", "dhclient -r eth0; timeout 12 dhclient -1 -v eth0 2>&1 | grep -E 'DHCP|No' ; ip -4 addr show eth0 | grep inet || echo 'eth0: no IPv4 address'"),
           ("r-hq", "pgrep -a dhcrelay || echo 'dhcrelay: not running'"),
           ("dns01", "grep -c DHCPDISCOVER /var/log/dnsmasq.log; tail -n 3 /var/log/dnsmasq.log | grep -i dhcp || echo 'no new DHCP requests reached the server'")],
          "The guest VLAN has no DHCP server of its own; broadcasts must be relayed by r-hq (like `ip helper-address`). "
          "With dhcrelay stopped the DISCOVER broadcasts never leave the VLAN, so dns01 never sees them.",
          [("r-hq", RELAY + " && pgrep -a dhcrelay")],
          [("pc-guest", "timeout 12 dhclient -1 -v eth0 2>&1 | grep -E 'DHCP(OFFER|ACK|REQUEST)|bound'; ip -4 -o addr show eth0 | awk '{print $4}'")]),

    Fault(3, "DNS service down",
          "Users report 'the intranet is down', but it still works by IP address.",
          [("dns01", "pkill dnsmasq")],
          [("pc-hq1", "curl -s -m4 http://intranet.corp.lab || echo 'curl: (6) Could not resolve host: intranet.corp.lab'"),
           ("pc-hq1", "curl -s -m4 http://10.10.1.195"),
           ("pc-hq1", "dig +time=2 +tries=1 intranet.corp.lab | grep -E 'status|timed out|connection' || true"),
           ("pc-hq1", "ping -c1 -W1 10.10.1.194 | tail -2"),
           ("pc-hq1", "nc -zvu -w2 10.10.1.194 53 2>&1; nmap -sU -p53 10.10.1.194 2>/dev/null | grep 53/")],
          "The server is up (ping replies) and the web server works by IP, so the network path is fine. "
          "UDP/53 is closed on dns01: the resolver process is down. Name resolution is the failing layer, not the network.",
          [("dns01", "dnsmasq --conf-file=/lab/dnsmasq.conf && pgrep -a dnsmasq")],
          [("pc-hq1", "dig +short intranet.corp.lab"), ("pc-hq1", "curl -s -m3 http://intranet.corp.lab")]),

    Fault(4, "Firewall rule blocks HTTP to the intranet",
          "After a firewall change, staff cannot open the intranet; ping to the server still works.",
          [("r-hq", "iptables -I FORWARD 1 -s 10.10.0.0/24 -d 10.10.1.195 -p tcp --dport 80 -j DROP")],
          [("pc-hq1", "ping -c2 -W1 10.10.1.195 | tail -2"),
           ("pc-hq1", "nc -zv -w3 10.10.1.195 80 2>&1 || true"),
           ("pc-hq1", "traceroute -n -T -p 80 -w1 -q1 -m4 10.10.1.195"),
           ("r-hq", "iptables -L FORWARD -v -n --line-numbers | head -6")],
          "ICMP passes but TCP/80 times out, and the TCP traceroute dies right after the router. "
          "Rule 1 in r-hq's FORWARD chain drops TCP/80 from the staff VLAN to web01 and its packet counter is increasing.",
          [("r-hq", "iptables -D FORWARD -s 10.10.0.0/24 -d 10.10.1.195 -p tcp --dport 80 -j DROP && iptables -L FORWARD -n --line-numbers | head -4")],
          [("pc-hq1", "nc -zv -w3 10.10.1.195 80 2>&1")]),

    Fault(5, "Wrong OSPF network statement at the branch",
          "HQ cannot reach the branch LAN although the VPN and OSPF adjacency are up.",
          [("r-br", "vtysh -c 'conf t' -c 'router ospf' -c 'no network 10.10.1.0/25 area 0' -c 'network 10.10.10.0/25 area 0'")],
          [("pc-hq1", "ping -c2 -W1 {br} | tail -2"),
           ("r-hq", "vtysh -c 'show ip ospf neighbor'"),
           ("r-hq", "vtysh -c 'show ip route ospf'"),
           ("r-br", "vtysh -c 'show running-config' | sed -n '/router ospf/,/exit/p'")],
          "The adjacency is Full, so the tunnel and OSPF hellos work, but r-hq has no route to 10.10.1.0/25. "
          "On r-br the network statement was typed as 10.10.10.0/25, which matches no interface, so the branch LAN is never advertised.",
          [("r-br", "vtysh -c 'conf t' -c 'router ospf' -c 'no network 10.10.10.0/25 area 0' -c 'network 10.10.1.0/25 area 0'")],
          [("r-hq", "sleep 3; vtysh -c 'show ip route ospf' | grep 10.10.1.0"), ("pc-hq1", "ping -c2 -W1 {br} | tail -2")]),

    Fault(6, "Site to site VPN tunnel down",
          "The branch has internet but cannot reach anything at HQ (intranet, DNS for corp.lab).",
          [("r-br", "ip link set wg0 down")],
          [("pc-br1", "traceroute -n -w1 -q1 -m4 10.10.1.195"),
           ("r-br", "ip -br link show wg0; wg show wg0 2>&1 | head -3"),
           ("r-hq", "sleep 21; vtysh -c 'show ip ospf neighbor'"),
           ("r-br", "vtysh -c 'show ip route 10.10.1.192/27'")],
          "Traffic for HQ dies at r-br. The tunnel interface wg0 is administratively down, the OSPF neighbor timed out "
          "(dead interval 20 s) and the HQ routes were withdrawn. Internet still works because it uses local NAT, not the VPN.",
          [("r-br", "ip link set wg0 up && ip addr replace 10.10.1.242/30 dev wg0 && ip -br link show wg0")],
          [("r-hq", "sleep 25; vtysh -c 'show ip ospf neighbor'"), ("pc-br1", "curl -s -m4 http://intranet.corp.lab")]),
]


def _fmt(cmd: str) -> str:
    return cmd.format(br=lease_ip("pc-br1"))


def run_fault(f: Fault, phase: str, t: Transcript | None = None) -> None:
    t = t or Transcript(f"fault-{f.id}")
    steps = {"inject": f.inject, "diagnose": f.diagnose, "fix": f.fix, "confirm": f.confirm}[phase]
    for node, cmd in steps:
        t.run(node, _fmt(cmd), timeout=90)


def runbook() -> None:
    for f in FAULTS:
        print(f"\n===== Fault {f.id}: {f.title} =====")
        t = Transcript(f"fault-{f.id}")
        t.note(f"FAULT {f.id}: {f.title}")
        t.note(f"Symptom: {f.symptom}")
        t.note("Inject (done by the instructor script):")
        run_fault(f, "inject", t)
        time.sleep(2)
        t.blank(); t.note("Diagnose")
        run_fault(f, "diagnose", t)
        t.blank(); t.note("Fix")
        run_fault(f, "fix", t)
        time.sleep(2)
        t.blank(); t.note("Confirm")
        run_fault(f, "confirm", t)
        t.save()
        time.sleep(3)
    verify("verify-after-runbook")


# ------------------------------------------------------------------ packet captures

def _start_capture(node: str, iface_cmd: str, filt: str, name: str) -> None:
    subprocess.Popen(["docker", "compose", "exec", "-d", node, "bash", "-c",
                      f"tcpdump -i {iface_cmd} -U -w /tmp/{name}.pcap {filt} >/dev/null 2>&1"], cwd=ROOT)
    time.sleep(1.5)


def _stop_and_copy(node: str, name: str) -> None:
    sh(node, "pkill -INT tcpdump; sleep 1")
    CAPTURES.mkdir(exist_ok=True)
    cid = subprocess.run(["docker", "compose", "ps", "-q", node], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    subprocess.run(["docker", "cp", f"{cid}:/tmp/{name}.pcap", str(CAPTURES / f"{name}.pcap")], check=True)
    print(f"captures/{name}.pcap")


def capture() -> None:
    # 1. DHCP DORA on the client side, and the relayed (unicast, giaddr) version at the server
    _start_capture("pc-hq2", "eth0", "port 67 or port 68", "01-dhcp-dora-client")
    _start_capture("dns01", "eth0", "port 67 or port 68", "02-dhcp-relayed-server")
    sh("pc-hq2", "dhclient -r eth0; timeout 15 dhclient -1 eth0", timeout=30)
    time.sleep(1)
    _stop_and_copy("pc-hq2", "01-dhcp-dora-client")
    _stop_and_copy("dns01", "02-dhcp-relayed-server")

    # 2. DNS lookup, TCP three way handshake, HTTP request
    _start_capture("pc-hq1", "eth0", "port 53 or port 80", "03-dns-tcp-http")
    sh("pc-hq1", "curl -s http://intranet.corp.lab >/dev/null")
    _stop_and_copy("pc-hq1", "03-dns-tcp-http")

    # 3. TLS handshake to the internet server (through NAT)
    _start_capture("pc-hq1", "eth0", "port 443", "04-tls-handshake")
    sh("pc-hq1", "curl -sk https://www.example.com >/dev/null")
    _stop_and_copy("pc-hq1", "04-tls-handshake")

    # 4. NAT: same flow before (private source) and after (public source) the HQ router
    _start_capture("isp", "any", "host 192.0.2.10 and port 80", "05-nat-public-side")
    sh("pc-hq1", "curl -s http://www.example.com >/dev/null")
    _stop_and_copy("isp", "05-nat-public-side")

    # 5. VPN: encrypted on the internet, clear inside the tunnel
    br = lease_ip("pc-br1")
    _start_capture("isp", "any", "udp port 51820", "06-vpn-encrypted-on-internet")
    _start_capture("r-hq", "wg0", "icmp", "07-vpn-inside-tunnel")
    sh("pc-hq1", f"ping -c3 {br}")
    _stop_and_copy("isp", "06-vpn-encrypted-on-internet")
    _stop_and_copy("r-hq", "07-vpn-inside-tunnel")

    # 6. ARP spoofing attack: attacker claims to be the gateway for pc-hq1
    victim = lease_ip("pc-hq1")
    sh("pc-hq1", "ip neigh flush all; ping -c1 -W1 10.10.0.1 >/dev/null")
    t = Transcript("arp-spoof")
    t.note("Before the attack: gateway MAC as seen by the victim")
    t.run("pc-hq1", "ip neigh show 10.10.0.1")
    t.run("attacker", "ip -br link show eth0")
    _start_capture("pc-hq1", "eth0", "arp", "08-arp-spoofing")
    t.blank(); t.note("Attack: attacker poisons the victim's ARP cache for 10.10.0.1")
    t.run("attacker", f"timeout 8 arpspoof -i eth0 -t {victim} 10.10.0.1 2>&1 | head -4", timeout=30)
    t.blank(); t.note("After: the victim now sends gateway traffic to the attacker's MAC")
    t.run("pc-hq1", "ip neigh show 10.10.0.1")
    _stop_and_copy("pc-hq1", "08-arp-spoofing")
    sh("pc-hq1", "ip neigh flush all; ping -c1 -W1 10.10.0.1 >/dev/null")
    t.blank(); t.note("Recovery: cache flushed, real gateway MAC learned again")
    t.run("pc-hq1", "ip neigh show 10.10.0.1")
    t.save()

    # 7. OSPF hellos over the tunnel
    _start_capture("r-hq", "wg0", "proto ospf", "09-ospf-hello")
    time.sleep(11)
    _stop_and_copy("r-hq", "09-ospf-hello")


# ------------------------------------------------------------------ cli

def main(argv: list[str]) -> int:
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    cmd = argv[0]
    if cmd == "verify":
        return 0 if verify() else 1
    if cmd == "runbook":
        runbook()
        return 0
    if cmd == "capture":
        capture()
        return 0
    if cmd == "fault":
        if len(argv) < 2 or argv[1] == "list":
            for f in FAULTS:
                print(f"{f.id}. {f.title}\n   symptom: {f.symptom}")
            return 0
        f = FAULTS[int(argv[1]) - 1]
        run_fault(f, argv[2] if len(argv) > 2 else "diagnose")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
