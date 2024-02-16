#!/bin/bash
# ISP router: connects the two sites' public links and the "internet" segment. No private routes.
. /lab/scripts/lib.sh
ip route del default 2>/dev/null   # the lab internet is closed: no route to the real one
log "ISP routing between 203.0.113.0/29, 198.51.100.0/29 and 192.0.2.0/24"
touch /tmp/ready
exec sleep infinity
