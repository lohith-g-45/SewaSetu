#!/usr/bin/env bash
# Build the submission zip: the whole repo INCLUDING .git history (the test-first
# commit trail is part of the deliverable), but EXCLUDING the 24 MB production
# seed and the large log archive. Verifies the result is under 100 MB.
set -eu

cd "$(dirname "$0")/.."
OUT="${1:-sewasetu-submission.zip}"
OUT="$(cd "$(dirname "$OUT")" && pwd)/$(basename "$OUT")"

rm -f "$OUT"

# Exclusions: real secrets (.env and any .env.* — but NOT .env.example), the
# seed dump, any log archives, local caches and virtualenvs. .git is included.
zip -r -q "$OUT" . \
  -x ".env" -x ".env.*" -x "*/.env" -x "*/.env.*" \
  -x "seed/seed.sql" \
  -x "logs/*" \
  -x "*.log" \
  -x "**/__pycache__/*" \
  -x ".pytest_cache/*" \
  -x "*.pyc" \
  -x ".venv/*" -x "venv/*" \
  -x "evals/results.json" \
  -x "*.zip"

# .env.* excludes .env.example too, so add that one back (it ships).
[ -f .env.example ] && zip -q "$OUT" .env.example

# Safety net: refuse to ship if any real env file slipped in (anything whose
# basename is .env or .env.<something> other than .env.example).
LEAK="$(unzip -Z1 "$OUT" | awk -F/ '{print $NF}' \
          | grep -E '^\.env($|\.)' | grep -vx '.env.example' || true)"
if [ -n "$LEAK" ]; then
  echo "ERROR: refusing to ship — the zip would contain secret env file(s):" >&2
  printf '  %s\n' $LEAK >&2
  rm -f "$OUT"
  exit 1
fi

SIZE_BYTES=$(wc -c < "$OUT")
SIZE_MB=$(( SIZE_BYTES / 1024 / 1024 ))
echo "Wrote $OUT (${SIZE_MB} MB)"

if [ "$SIZE_BYTES" -gt $((100 * 1024 * 1024)) ]; then
  echo "ERROR: submission exceeds 100 MB" >&2
  exit 1
fi
echo "OK: under 100 MB, .git included, .env/secrets and seed.sql excluded (.env.example kept)"
