#!/usr/bin/env bash
# One-time preparation of a fresh Hostinger VPS (Ubuntu 22.04 / 24.04). Run as root:
#
#   curl -fsSL https://raw.githubusercontent.com/<owner>/<repo>/main/deploy/scripts/server-setup.sh -o server-setup.sh
#   sudo bash server-setup.sh git@github.com:<owner>/<repo>.git
#
# (Private repo: download the file by copy/paste instead, or scp it.)
# It installs Docker, creates the unprivileged `deploy` user, opens only ports 22/80/443, adds fail2ban and
# automatic security updates, and prints the GitHub deploy key to add (read-only) before cloning.
set -euo pipefail
REPO_URL="${1:-}"
APP_DIR=/opt/tsheet
[ "$(id -u)" = 0 ] || { echo "Run as root (sudo)."; exit 1; }

echo "== Packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update -y
apt-get upgrade -y
apt-get install -y ca-certificates curl git ufw fail2ban unattended-upgrades

echo "== Docker"
if ! command -v docker >/dev/null; then curl -fsSL https://get.docker.com | sh; fi
mkdir -p /etc/docker
cat > /etc/docker/daemon.json <<'JSON'
{ "log-driver": "json-file", "log-opts": { "max-size": "20m", "max-file": "5" }, "live-restore": true }
JSON
systemctl enable --now docker
systemctl restart docker

echo "== deploy user"
id deploy >/dev/null 2>&1 || adduser --disabled-password --gecos "" deploy
usermod -aG docker deploy
install -d -m 700 -o deploy -g deploy /home/deploy/.ssh
touch /home/deploy/.ssh/authorized_keys && chmod 600 /home/deploy/.ssh/authorized_keys && chown deploy:deploy /home/deploy/.ssh/authorized_keys
if [ ! -f /home/deploy/.ssh/id_ed25519 ]; then
  sudo -u deploy ssh-keygen -t ed25519 -N "" -C "tsheet-vps-deploy" -f /home/deploy/.ssh/id_ed25519 >/dev/null
fi
sudo -u deploy bash -c 'ssh-keyscan github.com >> ~/.ssh/known_hosts 2>/dev/null; sort -u -o ~/.ssh/known_hosts ~/.ssh/known_hosts'

echo "== Firewall (only SSH, HTTP, HTTPS)"
ufw default deny incoming
ufw default allow outgoing
ufw allow OpenSSH
ufw allow 80/tcp
ufw allow 443/tcp
ufw allow 443/udp
ufw --force enable

echo "== fail2ban and automatic security updates"
systemctl enable --now fail2ban
dpkg-reconfigure -f noninteractive unattended-upgrades

echo "== Swap (a safety net if memory spikes)"
if ! swapon --show | grep -q .; then
  fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
  grep -q '/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi
sysctl -w vm.swappiness=10 >/dev/null; echo 'vm.swappiness=10' > /etc/sysctl.d/99-tsheet.conf

echo "== App folder"
install -d -o deploy -g deploy "$APP_DIR"

if [ -n "$REPO_URL" ] && [ ! -d "$APP_DIR/.git" ]; then
  echo
  echo "Add this key to GitHub: repo -> Settings -> Deploy keys -> Add (read-only):"
  echo "------------------------------------------------------------------"
  cat /home/deploy/.ssh/id_ed25519.pub
  echo "------------------------------------------------------------------"
  read -r -p "Press Enter once the key is added to clone the repository... " _
  sudo -u deploy git clone "$REPO_URL" "$APP_DIR"
fi

cat <<MSG

Done. Next steps:
  1. Put the GitHub Actions deploy key's PUBLIC half into /home/deploy/.ssh/authorized_keys
     (the private half goes into the repo secret VPS_SSH_KEY).
  2. As the deploy user:  cd $APP_DIR/deploy && cp .env.prod.example .env && nano .env && chmod 600 .env
  3. docker login ghcr.io   (only if the image packages are private; use a token with read:packages)
  4. bash ./scripts/bootstrap.sh
  5. Optional hardening once key login works:  disable password SSH in /etc/ssh/sshd_config
     (PasswordAuthentication no, PermitRootLogin prohibit-password) and  systemctl restart ssh
MSG
