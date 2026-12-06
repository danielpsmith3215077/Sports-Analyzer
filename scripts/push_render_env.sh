#!/usr/bin/env bash
# One-shot: push DATABASE_URL (+ dashboard DEMO/SAAS) to Render.
#
# Prerequisite (one-time, ~30 seconds):
#   1. Open https://dashboard.render.com/u/settings#api-keys
#   2. Create API Key → copy rnd_...
#   3. Run this script:
#        RENDER_API_KEY=rnd_xxx ./scripts/push_render_env.sh
#      or paste when prompted.
#
# Never prints secret values.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

load_dotenv_key() {
  local key="$1"
  if [[ -f .env.local ]]; then
    local line
    line=$(grep -E "^${key}=" .env.local | tail -1 || true)
    if [[ -n "$line" ]]; then
      export "$key=${line#*=}"
      # strip optional quotes
      val="${!key}"
      val="${val%\"}"; val="${val#\"}"
      val="${val%\'}"; val="${val#\'}"
      export "$key=$val"
    fi
  fi
}

load_dotenv_key RENDER_API_KEY
load_dotenv_key DATABASE_URL
load_dotenv_key DEMO_ACCESS_TOKEN
load_dotenv_key OWNER_ACCESS_TOKEN
load_dotenv_key SAAS_API_URL
load_dotenv_key ADMIN_API_KEY
load_dotenv_key STRIPE_SECRET_KEY
load_dotenv_key STRIPE_WEBHOOK_SECRET
load_dotenv_key STRIPE_INDIVIDUAL_PRICE_ID
load_dotenv_key STRIPE_ENTERPRISE_PRICE_ID

if [[ -z "${RENDER_API_KEY:-}" ]]; then
  echo "============================================================"
  echo " Create a Render API key (Account Settings → API Keys):"
  echo "   https://dashboard.render.com/u/settings#api-keys"
  echo "============================================================"
  if [[ -t 0 ]]; then
    echo -n "Paste RENDER_API_KEY (hidden): "
    read -rs RENDER_API_KEY
    echo
    export RENDER_API_KEY
  else
    echo "Non-interactive shell: set RENDER_API_KEY and re-run."
    exit 2
  fi
  if [[ -f .env.local ]] && ! grep -q '^RENDER_API_KEY=' .env.local; then
    printf '\nRENDER_API_KEY=%s\n' "$RENDER_API_KEY" >> .env.local
    echo "[push] Saved RENDER_API_KEY to .env.local (gitignored)"
  fi
fi

if [[ -z "${DATABASE_URL:-}" ]]; then
  echo "ERROR: DATABASE_URL missing from .env.local"
  exit 1
fi

echo "[push] sportsanalyzer-api ← DATABASE_URL ADMIN_API_KEY (+ Stripe if present)"
python3 scripts/render_set_env.py sportsanalyzer-api \
  DATABASE_URL ADMIN_API_KEY \
  STRIPE_SECRET_KEY STRIPE_WEBHOOK_SECRET \
  STRIPE_INDIVIDUAL_PRICE_ID STRIPE_ENTERPRISE_PRICE_ID

echo "[push] sportsanalyzer-dashboard ← DEMO_ACCESS_TOKEN SAAS_API_URL"
python3 scripts/render_set_env.py sportsanalyzer-dashboard \
  DEMO_ACCESS_TOKEN SAAS_API_URL

echo "[push] Polling /validate until DB path recovers..."
# License tokens come from the environment only. Do not hardcode them:
# this repository is public, and a committed token is a live credential.
if [[ -z "${OWNER_ACCESS_TOKEN:-}" ]]; then
  echo "[skip] OWNER_ACCESS_TOKEN is unset. Not polling /validate."
  echo "       Set OWNER_ACCESS_TOKEN in .env.local to enable this check."
  exit 0
fi

for i in $(seq 1 36); do
  code=$(curl -s -o /tmp/sa_val.json -w "%{http_code}" \
    "https://sportsanalyzer-api.onrender.com/validate/${OWNER_ACCESS_TOKEN}" 2>/dev/null || echo 000)
  body=$(head -c 200 /tmp/sa_val.json 2>/dev/null || true)
  echo "[poll $i/36] HTTP $code"
  if [[ "$code" == "200" ]] && echo "$body" | grep -q '"valid"'; then
    echo "[ok] owner validate responded"
    if [[ -n "${DEMO_ACCESS_TOKEN:-}" ]]; then
      demo_code=$(curl -s -o /tmp/sa_demo.json -w "%{http_code}" \
        "https://sportsanalyzer-api.onrender.com/validate/${DEMO_ACCESS_TOKEN}" 2>/dev/null || echo 000)
      echo "[ok] demo HTTP ${demo_code}"
    fi
    exit 0
  fi
  sleep 10
done
echo "[fail] Timed out — check Render Events/Logs for sportsanalyzer-api"
exit 1
