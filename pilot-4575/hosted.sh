#!/usr/bin/env bash
set -euo pipefail
export CI=1 TZ=UTC LC_ALL=C ASTRO_TELEMETRY_DISABLED=1 PYTHONOPTIMIZE=0 GIT_NO_REPLACE_OBJECTS=1
repo="$PWD"
pilot="$repo/pilot-4575"
tracker="$repo/tracker"
pin=c3f81aadf82b13517350a9dfb30160b2a84c6120
[[ "$(git -C "$tracker" rev-parse HEAD)" == "$pin" ]]
[[ "$(git -C "$tracker" status --porcelain=v1)" == "" ]]
[[ "$(node --version)" == v24.22.3 && "$(pnpm --version)" == 11.1.1 ]]
(cd "$pilot" && sha256sum -c SHA256SUMS)
printf '%s  %s\n' \
  70d8f6cb7de73c586d05c168bdf52101a7ffb36976bab621c62818b9c0d9a185 "$tracker/scripts/verify-reader-archive.py" \
  1c00ed9a0b88a7da9deb885eb8000b901831ed161e6e6b6b3b1b70c5c10535de "$tracker/scripts/__tests__/test_verify_reader_archive.py" | sha256sum -c -
work=$(mktemp -d "$RUNNER_TEMP/civic-4575.XXXXXXXX")
mkdir -m 700 "$work/run"
archive="$work/olrc.zip"
curl --fail --silent --show-error --proto '=https' --max-time 180 --max-filesize 108735664 \
  'https://uscode.house.gov/download/releasepoints/us/pl/119/154/xml_uscAll@119-154.zip' -o "$archive"
echo "c86f7ded723834e42a5daad41b7f1d30d93435d83587e8dbdf309b33b00c2b4e  $archive" | sha256sum -c -
python3 - "$archive" "$work/usc02.xml" <<'PY'
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile
import sys
with ZipFile(sys.argv[1]) as f:
    item, = [z for z in f.infolist() if z.filename == "usc02.xml"]
    if item.file_size != 8758710 or item.is_dir():
        raise SystemExit("unrecognized XML member")
    raw = f.read(item)
if sha256(raw).hexdigest() != "9597fbec3ad28092b7ed17ff237857589db1dd1e2bc2f38ace99403d44ce09eb":
    raise SystemExit("wrong official member")
with Path(sys.argv[2]).open("xb") as out:
    out.write(raw)
PY
(cd "$tracker" && pnpm install --registry=https://registry.npmjs.org --frozen-lockfile --ignore-scripts)
# Follow the existing read-only pilot isolation pattern; source processing runs networkless.
sudo -n unshare --net -- bash -ceu 'ip link set lo up
exec setpriv --reuid="$1" --regid="$2" --init-groups env -i PATH="$3" HOME="$4" TZ=UTC LC_ALL=C CI=1 ASTRO_TELEMETRY_DISABLED=1 GIT_NO_REPLACE_OBJECTS=1 bash "$5/offline.sh" "$6" "$7"
' _ "$(id -u)" "$(id -g)" "$PATH" "$HOME" "$pilot" "$tracker" "$work"
