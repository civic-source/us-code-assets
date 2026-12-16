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
stage() {
  local key=$1 output=$2 rc
  shift 2
  [[ "$key" =~ ^[a-z][a-z0-9-]*$ ]]
  printf 'phase %s started\n' "$key"
  if "$@" > "$output" 2> "$out/$key.stderr"; then
    printf 'phase %s passed\n' "$key"
  else
    rc=$?
    printf 'phase %s failed with status %s\n' "$key" "$rc" >&2
    python3 "$self/diagnose.py" "$output" "$out/$key.stderr" >&2 || true
    return "$rc"
  fi
}
pin=9597fbec3ad28092b7ed17ff237857589db1dd1e2bc2f38ace99403d44ce09eb
witness=9afa779078901906884adc58a98779f040c1a2d563458ba5756ab75226867db5
printf '%s  %s\n' "$pin" "$source" "$witness" "$self/source-footnote-proof.json" | sha256sum -c -
pagefind="$tracker/node_modules/.pnpm/@pagefind+linux-x64@1.5.2/node_modules/@pagefind/linux-x64/bin/pagefind_extended"
esbuild="$tracker/node_modules/.pnpm/@esbuild+linux-x64@0.28.2/node_modules/@esbuild/linux-x64/bin/esbuild"
astro="$tracker/apps/web/node_modules/astro/bin/astro.mjs"
printf '%s  %s\n' 70cb6d23d6508bb18e77fd5403e99d7ede0ae9d2eef1ab9f049411e0c12ec380 "$pagefind" \
  e1698a3d5c6c0798fee4fd3b5cc816651f460c63d390a7a26ea4beb0b1884100 "$esbuild" | sha256sum -c -
stage source-inventory "$out/owner-inventory.json" python3 "$tracker/scripts/python/owned_title_inventory.py" \
  --xml "$source" --source-sha256 "$pin" --title 2 --release 'PL 119-154'
inventory=$(sha256sum "$out/owner-inventory.json" | cut -d' ' -f1)
cd -- "$tracker"
stage stage-title "$out/staging.json" node_modules/.bin/tsx scripts/stage-owned-title.ts \
  --xml "$source" --source-sha256 "$pin" --inventory "$out/owner-inventory.json" \
  --inventory-sha256 "$inventory" --output "$out/candidate.json" --title 2 --release 'PL 119-154' \
  --generated-at 2026-12-15T00:00:00.000Z --body-profile source-fidelity-v1
cp -R -- "$self/rehearsal" "$out/reader"
ln -s -- "$tracker/apps/web/node_modules" "$out/reader/node_modules"
stage render-source "$out/render.json" node_modules/.bin/tsx "$self/render.mts" "$tracker" "$out/candidate.json" \
  "$self/source-footnote-proof.json" "$out/reader/src/fixture.json"
cd -- "$out/reader"
# Use the dependency's pinned Node entrypoint directly, not a developer-machine bin shim.
stage astro-build "$out/astro.log" env ESBUILD_BINARY_PATH="$esbuild" node "$astro" build --outDir "$out/site"
stage archive-readback "$out/verification.json" python3 "$self/verify.py" "$source" "$out/site" "$out"
stage pagefind-build "$out/pagefind.log" "$pagefind" --site "$out/site"
stage pagefind-readback "$out/search.json" node "$self/search.mjs" "$out/site"
cat "$out/verification.json" "$out/render.json" "$out/search.json"
