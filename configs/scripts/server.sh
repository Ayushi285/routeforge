#!/bin/bash
# Servers on a static address: replace Docker's default gateway with the real router.
. /lab/scripts/lib.sh
ip route replace default via "$GATEWAY"
case "$SERVICE" in
  dns)
    dnsmasq --conf-file=/lab/dnsmasq.conf
    log "dnsmasq (DNS + DHCP) started" ;;
  web)
    echo "<h1>CorpLab Intranet</h1><p>Served by web01 (10.10.1.195), HQ Servers VLAN 20</p>" > /var/www/html/index.html
    nginx; log "intranet nginx started" ;;
  inet)
    openssl req -x509 -newkey rsa:2048 -nodes -days 365 -subj "/CN=www.example.com" \
      -keyout /etc/ssl/private/site.key -out /etc/ssl/certs/site.crt 2>/dev/null
    cat > /etc/nginx/sites-enabled/default <<'NGX'
server { listen 80; listen 443 ssl; server_name www.example.com;
  ssl_certificate /etc/ssl/certs/site.crt; ssl_certificate_key /etc/ssl/private/site.key;
  location / { return 200 "Example public website on the simulated internet (192.0.2.10)\n"; } }
NGX
    nginx; log "internet web server started (http + https)" ;;
esac
touch /tmp/ready
exec sleep infinity
