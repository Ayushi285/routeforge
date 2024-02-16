#!/bin/bash
# Client: drop the Docker assigned address and get a real lease over DHCP (DORA).
. /lab/scripts/lib.sh
ip -4 addr flush dev eth0
ip route flush default 2>/dev/null
dhclient -v eth0 2>/var/log/dhclient.log &
# Docker bind-mounts resolv.conf, so mirror the DNS server from the lease into it.
while true; do
  dns=$(awk '/domain-name-servers/ {gsub(/;/,""); print $3}' /var/lib/dhcp/dhclient.leases 2>/dev/null | tail -1)
  dom=$(awk -F'"' '/option domain-name / {print $2}' /var/lib/dhcp/dhclient.leases 2>/dev/null | tail -1)
  if [ -n "$dns" ] && ! grep -q "$dns" /etc/resolv.conf; then
    printf "search %s\nnameserver %s\n" "$dom" "$dns" > /etc/resolv.conf
    log "lease $(ip -4 -o addr show eth0 | awk '{print $4}') dns $dns"
    touch /tmp/ready
  fi
  sleep 3
done
