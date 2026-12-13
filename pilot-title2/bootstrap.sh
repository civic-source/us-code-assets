set -euo pipefail
P="$PWD/pilot-title2"
mode=${CIVIC_TITLE2_MODE:-all}
[[ $mode == all || $mode == private-1511 ]]
T="$PWD/tracker"
test "$(git -C "$T" rev-parse HEAD)" = ddccc9eba2132d0e41e9f3b92452957ff7868d24
(cd "$P" && sha256sum -c SHA256SUMS >/dev/null)
test "$(node -v)" = v24.22.3
test "$(pnpm -v)" = 11.1.1
if [[ ${1:-} == offline ]]; then
work=$2
test -z "$(ip -o route show default)"
ip -o link | awk -F': ' '$2!="lo" {exit 1}'
test "$(cat /sys/class/net/lo/flags)" != 0x8
python -B "$P/chrome_canary.py"
else
work=$(mktemp -d "$RUNNER_TEMP/title2.XXXXXXXX")
mkdir -m 700 "$work/temp"
python -B -c 'import sys;from pathlib import Path;sys.path.insert(0,sys.argv[1]);from runner import gate;gate(Path(sys.argv[2]),Path(sys.argv[3]))' "$P" "$work/temp" "$work"
python "$P/materialize.py" "$T" "$work"
(cd "$T" && pnpm install --registry=https://registry.npmjs.org --frozen-lockfile --ignore-scripts)
curl --fail --silent --show-error --proto '=https' --max-time 180 --max-filesize 108735664 https://uscode.house.gov/download/releasepoints/us/pl/119/154/xml_uscAll@119-154.zip -o "$work/all.zip"
exec sudo -n unshare --net -- bash -ceu 'ip link set lo up; exec setpriv --reuid="$1" --regid="$2" --init-groups env PATH="$3" RUNNER_TEMP="$4" HOME="$5" CIVIC_TITLE2_MODE="$7" bash pilot-title2/bootstrap.sh offline "$6"' _ "$(id -u)" "$(id -g)" "$PATH" "$RUNNER_TEMP" "$HOME" "$work" "$mode"
fi
(cd "$T" && pnpm --filter @civic-source/types --filter @civic-source/shared -r build)
ln -s "$T/packages/transformer/node_modules" "$work/converter/node_modules"
ES="$T/node_modules/.pnpm/@esbuild+linux-x64@0.28.2/node_modules/@esbuild/linux-x64/bin/esbuild"
PF="$T/node_modules/.pnpm/@pagefind+linux-x64@1.5.2/node_modules/@pagefind/linux-x64/bin/pagefind_extended"
printf '%s  %s\n' e1698a3d5c6c0798fee4fd3b5cc816651f460c63d390a7a26ea4beb0b1884100 "$ES" 70cb6d23d6508bb18e77fd5403e99d7ede0ae9d2eef1ab9f049411e0c12ec380 "$PF" | sha256sum -c -
(cd "$work/converter" && "$ES" --bundle --platform=node --format=cjs --log-level=error < "$P/entry.ts" > "$P/producer-stage.cjs")
python -B "$P/handoff.py" "$work/all.zip" "$work/template" "$T/apps/web/node_modules" "$PF" "$work/temp" "$work/stage"
mkdir delivery
python -B "$P/smoke.py" "$work/stage" "$P/scope.gz" "$mode"
python -B "$P/pack.py" "$work/stage" delivery/checkpoint.tgz
python -B "$P/pack.py" "$work/stage" "$work/second.tgz"
cmp "$work/second.tgz" delivery/checkpoint.tgz
python - "$work/stage" "$mode" <<'PY'
import hashlib,json,pathlib,sys,subprocess
p=pathlib.Path
def h(x):return hashlib.sha256(x.read_bytes()).hexdigest()
sys.path.insert(0,'pilot-title2')
from transition import verified_stage_receipt
stage=p(sys.argv[1]);mode=sys.argv[2];pins=p('pilot-title2/pins.json');pkg=p('delivery/checkpoint.tgz')
report=dict(job='2.0',edition='pl-119-154',status='private-candidate',scope=h(p('pilot-title2/scope.gz')),pins=h(pins),manifest=h(stage/'manifest.json'),package=h(pkg),bytes=pkg.stat().st_size,identical_second_pack=True,chrome=subprocess.check_output(['google-chrome','--version'],text=True).strip(),producer=h(p('pilot-title2/producer-stage.cjs')))
receipt=verified_stage_receipt(stage,mode)
if receipt is not None:
 report['transition']=receipt
p('delivery/verification.json').write_text(json.dumps(report,sort_keys=True))
assert {x.name for x in p('delivery').iterdir()}=={'checkpoint.tgz','verification.json'}
PY