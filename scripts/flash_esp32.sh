#!/usr/bin/env bash
set -eo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
INDEX=https://espressif.github.io/arduino-esp32/package_esp32_index.json
command -v arduino-cli >/dev/null || { echo "Install Arduino CLI, or open firmware/buddy_guard/buddy_guard.ino in Arduino IDE 2."; exit 2; }
arduino-cli core update-index --additional-urls "$INDEX"
arduino-cli core install esp32:esp32@3.2.1 --additional-urls "$INDEX"
out="$(mktemp -d)"
trap 'rm -f "$out"/*.bin "$out"/*.elf "$out"/*.map "$out"/*.csv "$out"/*.json "$out"/*.txt; rmdir "$out" 2>/dev/null || true' EXIT
arduino-cli compile --fqbn esp32:esp32:esp32 --output-dir "$out" "$ROOT/firmware/buddy_guard"
if [[ "$#" == 1 ]]; then
  arduino-cli upload --fqbn esp32:esp32:esp32 --port "$1" --input-dir "$out" "$ROOT/firmware/buddy_guard"
else
  echo "Compile complete. To flash the matching classic board, rerun this script with its USB port."
fi
