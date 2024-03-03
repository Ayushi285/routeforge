#!/usr/bin/env python3
"""Generate docs/RUNBOOK.md from the fault definitions in labctl.py."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import labctl as m  # noqa: E402

LAYERS = {1: ("3 (routing, host)", "`ip route`, `arping`"), 2: ("7 (DHCP)", "`dhclient -v`, `pgrep dhcrelay`"),
          3: ("7 (DNS)", "`dig`, `nc -zu 53`"), 4: ("4 (firewall)", "`nc -zv`, `iptables -L -v`"),
          5: ("3 (OSPF)", "`show ip route ospf`"), 6: ("3 (VPN tunnel)", "`traceroute`, `wg show`")}

out = ["# Troubleshooting runbook", "",
       "Six faults an L1 network or SOC monitoring analyst meets every week. For each one: the symptom users report, "
       "the commands used to narrow it down (bottom up through the OSI layers), the root cause and the fix.",
       "", "```bash", "python3 labctl.py fault list", "python3 labctl.py fault 3 inject", "python3 labctl.py fault 3 diagnose",
       "python3 labctl.py fault 3 fix", "python3 labctl.py runbook   # all six, recorded to docs/transcripts/", "```", "",
       "| # | Fault | Layer | Key command |", "|---|---|---|---|"]
out += [f"| {f.id} | {f.title} | {LAYERS[f.id][0]} | {LAYERS[f.id][1]} |" for f in m.FAULTS]
for f in m.FAULTS:
    out += ["", f"## Fault {f.id}: {f.title}", "", f"**Symptom:** {f.symptom}", "", "**Diagnose**", "", "```bash"]
    out += [f"{n}# {c}" for n, c in f.diagnose]
    out += ["```", "", f"**Root cause:** {f.cause}", "", "**Fix**", "", "```bash"]
    out += [f"{n}# {c}" for n, c in f.fix] + ["```", "", "**Confirm**", "", "```bash"]
    out += [f"{n}# {c}" for n, c in f.confirm] + ["```"]
(ROOT / "docs/RUNBOOK.md").write_text("\n".join(out).replace("{br}", "<pc-br1-ip>") + "\n")
print("docs/RUNBOOK.md")
