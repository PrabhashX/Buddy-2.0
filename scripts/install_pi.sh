#!/usr/bin/env bash
set -eo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DATA="${BUDDY_DATA:-$HOME/.local/share/buddy}"
WS="$DATA/ros_ws"
VENV="$DATA/venv"
. /etc/os-release
if [[ "$ID" != ubuntu || "$VERSION_ID" != 24.04 || "$(uname -m)" != aarch64 ]]; then
  echo "This installer targets Ubuntu 24.04 LTS arm64 on the Pi. Use python -m buddy demo on a laptop." >&2
  exit 2
fi
if [[ "$EUID" == 0 ]]; then echo "Run as the normal desktop user. The installer calls sudo for OS packages." >&2; exit 2; fi
export LANG=C.UTF-8
profile="${1:-full}"
[[ "$profile" == full || "$profile" == minimal ]] || { echo "Use full or minimal"; exit 2; }
export BUDDY_MODELS="${BUDDY_MODELS:-$DATA/models}"
export BUDDY_DATA="$DATA"
export BUDDY_MOTION=0
mkdir -p "$DATA" "$WS"
sudo apt-get update
sudo apt-get install -y curl ca-certificates software-properties-common python3-venv
sudo add-apt-repository -y universe
if ! dpkg-query -W -f='${Status}' ros2-apt-source 2>/dev/null | grep -q 'install ok installed'; then
  release="$(curl -fsSL --retry 2 https://api.github.com/repos/ros-infrastructure/ros-apt-source/releases/latest | python3 -c 'import json,sys; print(json.load(sys.stdin)["tag_name"])')"
  [[ "$release" =~ ^[0-9A-Za-z.+_-]+$ ]] || { echo "Invalid ROS repository release" >&2; exit 1; }
  tmp="$(mktemp -d)"
  trap 'rm -f "$tmp/ros-source.deb"; rmdir "$tmp" 2>/dev/null || true' EXIT
  curl -fL --retry 2 -o "$tmp/ros-source.deb" "https://github.com/ros-infrastructure/ros-apt-source/releases/download/$release/ros2-apt-source_$release.noble_all.deb"
  sudo dpkg -i "$tmp/ros-source.deb"
fi
sudo apt-get update
sudo apt-get install -y ros-jazzy-ros-base ros-jazzy-launch-ros ros-jazzy-std-msgs python3-colcon-common-extensions build-essential \
    python3-tk python3-pip espeak-ng alsa-utils v4l-utils libportaudio2 libsndfile1 libgl1 libegl1 libgles2 libglib2.0-0t64
python3 -m venv --system-site-packages "$VENV"
PY="$VENV/bin/python"
if [[ "$profile" == full ]]; then
  "$PY" -m pip install --upgrade pip
  "$PY" -m pip install -r "$ROOT/requirements-pi.txt"
  "$PY" "$ROOT/scripts/fetch_models.py" --directory "$BUDDY_MODELS"
fi
source /opt/ros/jazzy/setup.bash
cd "$WS"
"$PY" "$(command -v colcon)" --log-base "$WS/log" build --base-paths "$ROOT" \
    --build-base "$WS/build" --install-base "$WS/install" --packages-select buddy_robot
source "$WS/install/setup.bash"
"$PY" -c 'import rclpy, std_msgs, tkinter, buddy; print(buddy.__version__)'
if [[ "$profile" == full ]]; then
  "$PY" -c 'import cv2, mediapipe, vosk, sounddevice, serial, openai'
  "$PY" -m buddy doctor --pi
  rm -f "$WS/install/PROFILE_MINIMAL"
else
  touch "$WS/install/PROFILE_MINIMAL"
fi
"$PY" -m buddy demo
"$PY" -m pip freeze --local > "$DATA/installed-python.txt"
printf 'BUDDY is installed. Run: bash "%s/scripts/start_pi.sh"\n' "$ROOT"
