#!/bin/bash
# Router bootstrap: default route, NAT, ACLs, WireGuard tunnel, OSPF (FRR), DHCP relay.
# Variables come from docker-compose: ROLE, WAN_IP, ISP_GW, WG_ADDR, PEER_ROLE, PEER_ENDPOINT,
# LAN_IPS (downstream DHCP interfaces), DHCP_SERVER, NAT_SRC.
set -u
. /lab/scripts/lib.sh

WAN_IF=$(ifname_for "$WAN_IP")
ip route replace default via "$ISP_GW" dev "$WAN_IF"
log "default route via ISP $ISP_GW on $WAN_IF"

# --- NAT (PAT) for internal users going to the internet
iptables -t nat -A POSTROUTING -s "$NAT_SRC" -o "$WAN_IF" -j MASQUERADE

# --- ACLs (HQ only): guest network may use DNS and the internet, nothing internal
if [ "$ROLE" = "hq" ]; then
  iptables -N ACL_GUEST
  iptables -A ACL_GUEST -d 10.10.1.194 -p udp --dport 53 -j ACCEPT
  iptables -A ACL_GUEST -d 10.10.1.194 -p tcp --dport 53 -j ACCEPT
  iptables -A ACL_GUEST -d 10.10.0.0/22 -j DROP
  iptables -A ACL_GUEST -j ACCEPT
  iptables -A FORWARD -s 10.10.1.128/26 -j ACL_GUEST
  log "guest ACL installed"
fi

# --- WireGuard site to site tunnel (keys generated on first boot, exchanged via shared volume)
umask 077
[ -f /keys/$ROLE.key ] || { wg genkey > /keys/$ROLE.key; wg pubkey < /keys/$ROLE.key > /keys/$ROLE.pub; }
until [ -f /keys/$PEER_ROLE.pub ]; do sleep 1; done
ip link add wg0 type wireguard
wg set wg0 private-key /keys/$ROLE.key listen-port 51820 \
   peer "$(cat /keys/$PEER_ROLE.pub)" endpoint "$PEER_ENDPOINT:51820" allowed-ips 0.0.0.0/0 persistent-keepalive 15
ip addr add "$WG_ADDR" dev wg0
ip link set wg0 mtu 1420 up
log "wg0 up $WG_ADDR -> $PEER_ENDPOINT"

# --- OSPF via FRR
cp /lab/frr/$ROLE.conf /etc/frr/frr.conf
chown frr:frr /etc/frr/frr.conf
/usr/lib/frr/frrinit.sh start >/dev/null
log "FRR started"

# --- DHCP relay: downstream LAN interfaces -> central DHCP server at HQ
# HQ: ISC dhcrelay with explicit downstream (-id) and upstream (-iu) interfaces.
# Branch: the upstream is the WireGuard tunnel. ISC dhcrelay listens with raw (LPF) sockets
# and never sees server replies arriving on a layer 3 tunnel, so the branch uses dnsmasq's
# relay mode, which works with ordinary UDP sockets (DNS disabled with port=0).
if [ "$ROLE" = "hq" ]; then
  ARGS=(); for ip in $LAN_IPS; do ARGS+=(-id "$(ifname_for "$ip")"); done
  ARGS+=(-iu "$(ifname_for 10.10.1.193)")
  echo "dhcrelay -4 ${ARGS[*]} $DHCP_SERVER" > /tmp/relay.cmd
else
  echo "dnsmasq --port=0 --dhcp-relay=$LAN_IPS,$DHCP_SERVER --interface=$(ifname_for "$LAN_IPS") --log-facility=/var/log/dhcp-relay.log --log-dhcp" > /tmp/relay.cmd
fi
bash -c "$(cat /tmp/relay.cmd)" 2>/var/log/dhcrelay.log
log "DHCP relay: $(cat /tmp/relay.cmd)"

touch /tmp/ready
exec sleep infinity
