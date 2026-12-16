#!/usr/bin/env bash
set -euo pipefail
export TZ=UTC LC_ALL=C ASTRO_TELEMETRY_DISABLED=1 CI=1 PYTHONHASHSEED=0 PYTHONOPTIMIZE=0
umask 077
if [[ $# -ne 3 ]]; then echo "usage: run.sh TRACKER_CHECKOUT PINNED_XML EMPTY_OUTPUT_DIR" >&2; exit 2; fi
tracker=$(realpath -- "$1")
source=$(realpath -- "$2")
out=$(realpath -- "$3")
self=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
[[ -d "$out" && -z "$(find "$out" -mindepth 1 -maxdepth 1 -print -quit)" ]]
pin=9597fbec3ad28092b7ed17ff237857589db1dd1e2bc2f38ace99403d44ce09eb
witness=9afa779078901906884adc58a98779f040c1a2d563458ba5756ab75226867db5
printf '%s  %s\n' "$pin" "$source" "$witness" "$self/source-footnote-proof.json" | sha256sum -c -
python3 "$tracker/scripts/python/owned_title_inventory.py" --xml "$source" --source-sha256 "$pin" \
  --title 2 --release 'PL 119-154' > "$out/owner-inventory.json"
inventory=$(sha256sum "$out/owner-inventory.json" | cut -d' ' -f1)
cd -- "$tracker"
node_modules/.bin/tsx scripts/stage-owned-title.ts --xml "$source" --source-sha256 "$pin" \
  --inventory "$out/owner-inventory.json" --inventory-sha256 "$inventory" --output "$out/candidate.json" \
  --title 2 --release 'PL 119-154' --generated-at 2026-12-15T00:00:00.000Z --body-profile source-fidelity-v1 > "$out/staging.json"
cp -R -- "$self/rehearsal" "$out/reader"
ln -s -- "$tracker/apps/web/node_modules" "$out/reader/node_modules"
node_modules/.bin/tsx "$self/render.mts" "$tracker" "$out/candidate.json" "$self/source-footnote-proof.json" \
  "$out/reader/src/fixture.json" > "$out/render.json"
cd -- "$out/reader"
node_modules/.bin/astro build --outDir "$out/site" > "$out/astro.log" 2>&1
python3 "$self/verify.py" "$source" "$out/site" "$out" > "$out/verification.json"
node_modules/.bin/pagefind --site "$out/site" > "$out/pagefind.log"
node "$self/search.mjs" "$out/site" > "$out/search.json"
cat "$out/verification.json" "$out/render.json" "$out/search.json"
