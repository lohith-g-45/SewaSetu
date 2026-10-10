#!/usr/bin/env bash
# Run the evals on the VM, in Docker, against the LIVE deployment — then publish
# the results straight to the running /evals dashboard (a shared volume), with
# NO Python on the host and NO git push required.
#
#   ./scripts/run_live_evals.sh
#
# What it does (one off-the-shelf container of the deployed image):
#   * creates an ISOLATED eval database (production data is never touched),
#   * runs the 10 agent scenarios + 9 unit checks against a throwaway instance
#     of the same image on that eval DB,
#   * runs a non-destructive probe against https://$SITE_ADDRESS (initialize +
#     authz) — the check that catches a 421/Host regression,
#   * writes results.json to the volume the live /evals serves, so the public
#     dashboard updates immediately.
#
# Why not point the whole harness at the public URL directly: the agent
# scenarios seed and TRUNCATE their database, which against production would
# wipe the real data. So they run on an isolated DB via the same image, while
# the public endpoint is exercised by the non-destructive live probe.
set -euo pipefail

cd "$(dirname "$0")/.."
[ -f .env ] || { echo "ERROR: run from the repo root with .env present"; exit 1; }

# Load .env so SITE_ADDRESS is available here (the app container already has the
# DB creds / SECRET_KEY / ADMIN_MCP_TOKEN from its own service env).
set -a; . ./.env; set +a
: "${SITE_ADDRESS:?set SITE_ADDRESS in .env}"
SITE_URL="https://${SITE_ADDRESS}"

echo "==> running live evals in Docker against ${SITE_URL}"
echo "    (isolated eval DB; production database is NOT touched)"
docker compose run --rm --no-deps \
  -v "$(pwd)/evals:/app/evals:ro" \
  -e SITE_URL="${SITE_URL}" \
  -e EVAL_RESULTS_OUT="/var/sewasetu/evals/results.json" \
  --entrypoint bash \
  app /app/deploy/run_evals_in_container.sh

echo
echo "==> done. The live dashboard now shows this run: ${SITE_URL}/evals"
echo "==> results.json path (inside the app container / shared volume):"
echo "      /var/sewasetu/evals/results.json"
echo "    copy it into the repo to commit later:"
echo "      docker compose cp app:/var/sewasetu/evals/results.json evals/results.json"
echo "      docker compose cp app:/var/sewasetu/evals/transcripts/. evals/transcripts/"
