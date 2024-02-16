#!/bin/bash
# Shared helpers. Docker names interfaces in an unpredictable order,
# so scripts find interfaces by the IP address assigned to them.
ifname_for() { ip -o -4 addr show | awk -v ip="$1" '{split($4, a, "/"); if (a[1] == ip) print $2}'; }
log() { echo "[$(date +%H:%M:%S)] $(hostname): $*"; }
