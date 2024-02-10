# One image for every node in the lab: routers, servers, clients, attacker.
FROM debian:bookworm-slim
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      frr isc-dhcp-relay isc-dhcp-client dnsmasq nginx-light openssl \
      iproute2 iptables wireguard-tools iputils-ping iputils-arping traceroute mtr-tiny \
      dnsutils curl netcat-openbsd tcpdump nmap dsniff procps ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && sed -i 's/^ospfd=no/ospfd=yes/' /etc/frr/daemons
CMD ["sleep", "infinity"]
