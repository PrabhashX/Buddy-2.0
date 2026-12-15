#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
out="$(mktemp -d)"
echo "Host simulations in $out"
for item in firmware_test sketch_bridge matrix; do
    c++ -std=c++17 -Itests/native "tests/native/$item.cpp" -o "$out/$item"
done
"$out/firmware_test"
python3 scripts/check_firmware_link.py "$out/sketch_bridge"
"$out/matrix" > "$out/D.csv"
python3 -m buddy.study D "$out/D.csv"
