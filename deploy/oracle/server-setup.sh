#!/usr/bin/env bash
# One-time setup of a fresh Oracle Cloud Ubuntu 24.04 VM (Ampere A1 / arm64).
#
#   scp deploy/oracle/server-setup.sh deploy/oracle/nginx-merosahara.conf ubuntu@SERVER:~
#   ssh ubuntu@SERVER 'DOMAIN=merosahara.duckdns.org bash server-setup.sh'
#
# Safe to re-run. Installs Docker, nginx and Certbot; opens ports 80/443 in the
# VM firewall (Oracle images block them by default, separately from the cloud
# Security List); adds swap; creates /srv/merosahara.
set -euo pipefail

: "${DOMAIN:?Set DOMAIN, e.g. DOMAIN=merosahara.duckdns.org}"
APP_DIR=/srv/merosahara

echo "==> Packages"
sudo apt-get update -y
sudo apt-get install -y ca-certificates curl gnupg rsync nginx certbot python3-certbot-nginx \
    iptables-persistent unattended-upgrades

echo "==> Docker (official repo, includes the compose plugin)"
if ! command -v docker >/dev/null; then
    sudo install -m 0755 -d /etc/apt/keyrings
    curl -fsSL https://download.docker.com/linux/ubuntu/gpg | sudo gpg --dearmor -o /etc/apt/keyrings/docker.gpg
    sudo chmod a+r /etc/apt/keyrings/docker.gpg
    echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] \
https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" |
        sudo tee /etc/apt/sources.list.d/docker.list >/dev/null
    sudo apt-get update -y
    sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi
sudo usermod -aG docker "$USER"
sudo systemctl enable --now docker

echo "==> Firewall: allow HTTP/HTTPS (Oracle Ubuntu images REJECT them in iptables)"
for port in 80 443; do
    if ! sudo iptables -C INPUT -p tcp --dport "$port" -m state --state NEW -j ACCEPT 2>/dev/null; then
        # Insert before Oracle's catch-all REJECT rule.
        sudo iptables -I INPUT 6 -p tcp --dport "$port" -m state --state NEW -j ACCEPT
    fi
done
sudo netfilter-persistent save

echo "==> Swap (4 GB) — keeps image builds from running out of memory"
if ! swapon --show | grep -q /swapfile; then
    sudo fallocate -l 4G /swapfile
    sudo chmod 600 /swapfile
    sudo mkswap /swapfile
    sudo swapon /swapfile
    echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
fi

echo "==> Folders"
sudo mkdir -p "$APP_DIR"/{backend,frontend/dist,backups}
sudo chown -R "$USER":"$USER" "$APP_DIR"
mkdir -p "$APP_DIR"/backend/{static,media,logs,secrets,postgres_data,redis_data,minio_data}
chmod 700 "$APP_DIR"/backend/secrets

echo "==> nginx site"
if [ -f ~/nginx-merosahara.conf ]; then
    sed "s/__DOMAIN__/$DOMAIN/g" ~/nginx-merosahara.conf | sudo tee /etc/nginx/sites-available/merosahara.conf >/dev/null
    sudo ln -sf /etc/nginx/sites-available/merosahara.conf /etc/nginx/sites-enabled/merosahara.conf
    sudo rm -f /etc/nginx/sites-enabled/default
    echo '<!doctype html><title>Mero Sahara</title><p>Coming soon.</p>' >"$APP_DIR"/frontend/dist/index.html
    sudo nginx -t && sudo systemctl reload nginx
else
    echo "   (nginx-merosahara.conf not found in ~ — copy it next to this script and re-run)"
fi

echo "==> Automatic security updates"
sudo dpkg-reconfigure -f noninteractive unattended-upgrades

cat <<EOF

Done. Next:
  1. Log out and back in (so 'docker' works without sudo).
  2. Point $DOMAIN to this server's public IP (DuckDNS: paste the IP on duckdns.org).
  3. When DNS resolves, get HTTPS:
       sudo certbot --nginx -d $DOMAIN --redirect -m you@example.com --agree-tos
  4. From your laptop: deploy/oracle/deploy-backend.sh and deploy-frontend.sh
EOF
