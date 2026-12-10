#!/usr/bin/env bash
# Install or update Open House on LXC 447 (venv + systemd, no Docker).
# Safe to re-run. Leaves the spike service (8780) alone.
#
#   bash /opt/openhouse/app/deploy/install.sh            # install / update + restart
#   bash /opt/openhouse/app/deploy/install.sh --no-start # install only
set -euo pipefail

APP=/opt/openhouse/app
DATA=/opt/openhouse/data
VENV=/opt/openhouse/.venv
SPIKE=/opt/openhouse/spike
REPO=https://github.com/marctew/open-house.git   # public: no deploy key needed

say() { printf '\033[1;36m==>\033[0m %s\n' "$*"; }

# 1. Code
if [ -d "$APP/.git" ]; then
  say "Updating $APP"
  git -C "$APP" remote set-url origin "$REPO"
  git -C "$APP" pull --ff-only
elif [ ! -d "$APP" ]; then
  say "Cloning into $APP"
  git clone "$REPO" "$APP"
fi

# 2. Python deps (alexapy etc. are already in the spike venv)
say "pip install into $VENV"
"$VENV/bin/pip" install -q -e "$APP"

# 3. Data dir + Alexa cookies (reuse the spike login so there is no fresh OTP login, F14)
mkdir -p "$DATA/alexa/.storage" "$DATA/logs"
if [ -z "$(ls -A "$DATA/alexa/.storage" 2>/dev/null)" ] && [ -d "$SPIKE/logs/.storage" ]; then
  say "Copying spike Alexa cookies"
  cp -a "$SPIKE/logs/.storage/." "$DATA/alexa/.storage/"
fi

# 4. .env — built once from .env.example + the spike's Amazon creds. Never printed.
if [ ! -f "$APP/.env" ]; then
  say "Creating $APP/.env from .env.example + spike credentials"
  cp "$APP/.env.example" "$APP/.env"
  chmod 600 "$APP/.env"
  if [ -f "$SPIKE/.env" ]; then
    for k in AMAZON_DOMAIN AMAZON_EMAIL AMAZON_PASSWORD AMAZON_OTP_SECRET PUBLIC_BASE_URL; do
      line=$(grep -E "^${k}=" "$SPIKE/.env" | tail -1 || true)
      [ -n "$line" ] || continue
      # replace the key's line in .env without echoing the value
      python3 - "$APP/.env" "$k" "$line" <<'PY'
import sys, re
path, key, line = sys.argv[1:]
src = open(path).read().splitlines()
out = [line if re.match(rf"^{key}=", l) else l for l in src]
open(path, "w").write("\n".join(out) + "\n")
PY
    done
  fi
else
  say ".env exists — left as is"
fi

# 5. systemd
say "Installing systemd unit"
sudo -n cp "$APP/deploy/openhouse.service" /etc/systemd/system/openhouse.service
sudo -n systemctl daemon-reload
sudo -n systemctl enable openhouse >/dev/null

if [ "${1:-}" != "--no-start" ]; then
  say "Restarting openhouse"
  sudo -n systemctl restart openhouse
  for i in $(seq 1 20); do
    if curl -fsS http://127.0.0.1:8790/healthz >/dev/null 2>&1; then break; fi
    sleep 1
  done
  curl -fsS http://127.0.0.1:8790/healthz && echo
  curl -fsS http://127.0.0.1:8790/api/status | python3 -m json.tool | head -40
fi
say "Done. UI: http://$(hostname -I | awk '{print $1}'):8790/"
