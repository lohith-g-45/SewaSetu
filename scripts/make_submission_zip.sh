#!/usr/bin/env bash
# Build the submission zip: the whole repo INCLUDING .git history (the test-first
# commit trail is part of the deliverable), but EXCLUDING the 24 MB production
# seed and the large log archive. Verifies the result is under 100 MB.
set -eu

cd "$(dirname "$0")/.."
OUT="${1:-sewasetu-submission.zip}"
OUT="$(cd "$(dirname "$OUT")" && pwd)/$(basename "$OUT")"

rm -f "$OUT"

# Exclusions: the seed dump, any log archives, local caches and virtualenvs.
# .git is intentionally INCLUDED.
zip -r -q "$OUT" . \
  -x "seed/seed.sql" \
  -x "logs/*" \
  -x "*.log" \
  -x "**/__pycache__/*" \
  -x ".pytest_cache/*" \
  -x "*.pyc" \
  -x ".venv/*" -x "venv/*" \
  -x "evals/results.json" \
  -x "*.zip"

SIZE_BYTES=$(wc -c < "$OUT")
SIZE_MB=$(( SIZE_BYTES / 1024 / 1024 ))
echo "Wrote $OUT (${SIZE_MB} MB)"

if [ "$SIZE_BYTES" -gt $((100 * 1024 * 1024)) ]; then
  echo "ERROR: submission exceeds 100 MB" >&2
  exit 1
fi
echo "OK: under 100 MB, .git included, seed.sql and logs excluded"
