#!/usr/bin/env bash
# One-shot deploy for a small (≈1 GB RAM) free-tier VM.
#
# Does the memory-sensitive things in the right order:
#   1. ensure a 2 GB swapfile exists (so the image build and the first-boot
#      100k-row seed load never OOM on a 1 GB box);
#   2. build images with low parallelism and no build cache bloat;
#   3. bring the stack up; Postgres loads schema+seed once on an empty volume,
#      then the app container applies migrations + the deemed-approval catch-up
#      + idempotent name repair on first boot (see app/deploy/entrypoint.sh);
#   4. wait for health and smoke-test.
#
# Safe to re-run. Must be run from the repo root on the VM (needs sudo for swap).
set -euo pipefail

cd "$(dirname "$0")/.."

SWAPFILE="${SWAPFILE:-/swapfile}"
SWAP_GB="${SWAP_GB:-2}"

# ---- 1. swap --------------------------------------------------------------
if ! swapon --show 2>/dev/null | grep -q "$SWAPFILE" && [ ! -e "$SWAPFILE" ]; then
  echo "==> creating ${SWAP_GB}G swap at $SWAPFILE"
  if command -v fallocate >/dev/null 2>&1; then
    sudo fallocate -l "${SWAP_GB}G" "$SWAPFILE"
  else
    sudo dd if=/dev/zero of="$SWAPFILE" bs=1M count=$((SWAP_GB*1024)) status=progress
  fi
  sudo chmod 600 "$SWAPFILE"
  sudo mkswap "$SWAPFILE"
  sudo swapon "$SWAPFILE"
  # Persist across reboots (idempotent).
  grep -q "$SWAPFILE" /etc/fstab || echo "$SWAPFILE none swap sw 0 0" | sudo tee -a /etc/fstab >/dev/null
  # Prefer RAM, fall back to swap only under real pressure.
  sudo sysctl -w vm.swappiness=10 >/dev/null || true
else
  echo "==> swap already present:"; swapon --show || true
fi
free -h || true

# ---- 2. low-parallelism build --------------------------------------------
[ -f .env ] || { echo "ERROR: copy .env.example to .env and fill it in first"; exit 1; }
export GIT_SHA="${GIT_SHA:-$(git rev-parse HEAD 2>/dev/null || echo unknown)}"

# Persist the resolved commit into .env so compose uses it for the build arg AND
# the runtime env, and /healthz and /evals always report the deployed SHA — even
# on a later plain `docker compose up` without this script's exported GIT_SHA.
if grep -qE '^GIT_SHA=' .env; then
  sed -i.bak -E "s|^GIT_SHA=.*|GIT_SHA=${GIT_SHA}|" .env && rm -f .env.bak
else
  printf 'GIT_SHA=%s\n' "$GIT_SHA" >> .env
fi
echo "==> pinned GIT_SHA=${GIT_SHA} in .env"

# Build one image at a time (COMPOSE_PARALLEL_LIMIT=1) and keep pip/compiler
# single-threaded so peak build memory stays low on a tiny box.
echo "==> building images (low parallelism)"
COMPOSE_PARALLEL_LIMIT=1 DOCKER_BUILDKIT=1 MAKEFLAGS="-j1" \
  docker compose build --parallel=false 2>/dev/null \
  || COMPOSE_PARALLEL_LIMIT=1 MAKEFLAGS="-j1" docker compose build

# ---- 3. up ----------------------------------------------------------------
echo "==> starting stack"
COMPOSE_PARALLEL_LIMIT=1 docker compose up -d

# ---- 4. wait for health + smoke ------------------------------------------
echo "==> waiting for app health (first boot also seeds + migrates + repairs)"
for i in $(seq 1 60); do
  sleep 3
  if docker compose ps app --format '{{.Health}}' 2>/dev/null | grep -q healthy; then
    echo "==> app healthy after ~$((i*3))s"; break
  fi
  [ "$i" = 60 ] && { echo "app did not become healthy; logs:"; docker compose logs --tail=40 app; exit 1; }
done

SITE="$(grep -E '^SITE_ADDRESS=' .env | cut -d= -f2-)"
echo "==> stack is up. Memory now:"; free -h || true
echo "==> smoke test"
if [ -n "${SITE:-}" ] && [ "$SITE" != ":80" ]; then
  ./scripts/smoke_test.sh "https://$SITE" || echo "(smoke over HTTPS failed; check Caddy cert for $SITE)"
else
  echo "set SITE_ADDRESS in .env to smoke over HTTPS; portal is on the app's port 8000"
fi
echo "==> done. Portal: https://${SITE:-<SITE_ADDRESS>}  Evals: /evals  Health: /healthz"
