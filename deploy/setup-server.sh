#!/usr/bin/env bash
# One-time setup of a fresh Ubuntu server (AWS EC2): installs Docker and starts the app.
# Run on the server from the project folder:   bash deploy/setup-server.sh
set -euo pipefail

if ! command -v docker >/dev/null 2>&1; then
  echo "==> Installing Docker"
  curl -fsSL https://get.docker.com | sudo sh
  sudo usermod -aG docker "$USER"
fi

if [ ! -f .env ]; then
  echo "ERROR: .env not found. Copy .env.example to .env and fill it in first (see docs/DEPLOY_AWS.md)." >&2
  exit 1
fi

# Set KEY=value in .env (replace the line if present, otherwise append)
set_env() {
  if grep -q "^$1=" .env; then sed -i "s|^$1=.*|$1=$2|" .env; else echo "$1=$2" >> .env; fi
}

# Fill DOMAIN / PUBLIC_BASE_URL from this server's public IP if they are empty
PUBLIC_IP=$(curl -fsS https://checkip.amazonaws.com | tr -d '[:space:]')
if ! grep -q '^DOMAIN=.\+' .env; then
  set_env DOMAIN "${PUBLIC_IP}.sslip.io"
  echo "==> DOMAIN set to ${PUBLIC_IP}.sslip.io"
fi
if ! grep -q '^PUBLIC_BASE_URL=https://.\+' .env; then
  set_env PUBLIC_BASE_URL "https://$(grep '^DOMAIN=' .env | cut -d= -f2)"
  echo "==> PUBLIC_BASE_URL set to $(grep '^PUBLIC_BASE_URL=' .env | cut -d= -f2)"
fi

echo "==> Building and starting (first time takes a few minutes)"
sudo docker compose -f docker-compose.prod.yml up -d --build

DOMAIN=$(grep '^DOMAIN=' .env | cut -d= -f2)
echo "==> Waiting for HTTPS to come up on https://${DOMAIN}/health"
for i in $(seq 1 30); do
  if curl -fsS "https://${DOMAIN}/health" >/dev/null 2>&1; then
    echo "==> Running: https://${DOMAIN}/health"
    echo
    echo "Twilio webhooks:"
    echo "  WhatsApp (Sandbox settings, 'When a message comes in'): https://${DOMAIN}/twilio/whatsapp/incoming"
    echo "  Voice (phone number, 'A call comes in'):                https://${DOMAIN}/twilio/voice/incoming"
    exit 0
  fi
  sleep 5
done
echo "Not reachable yet. Check: sudo docker compose -f docker-compose.prod.yml logs" >&2
exit 1
