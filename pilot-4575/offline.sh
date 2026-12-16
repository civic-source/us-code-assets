#!/usr/bin/env bash
set -euo pipefail
[[ $# -eq 2 ]]
tracker=$1
work=$2
pilot=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
[[ -z "$(ip -o route show default)" ]]
ip -o link | awk -F': ' '$2!="lo" {exit 1}'
(
  cd "$tracker"
  pnpm --filter @civic-source/transformer... -r build
  python3 -m unittest discover -s scripts/__tests__ -p test_verify_reader_archive.py
)
bash "$pilot/run.sh" "$tracker" "$work/usc02.xml" "$work/run"
sha256sum "$work/run/"{verification,render,search}.json
