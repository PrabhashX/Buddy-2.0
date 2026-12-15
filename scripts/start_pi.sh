#!/usr/bin/env bash
set -eo pipefail
DATA="${BUDDY_DATA:-$HOME/.local/share/buddy}"
export BUDDY_DATA="$DATA"
export BUDDY_MODELS="${BUDDY_MODELS:-$DATA/models}"
export BUDDY_PYTHON="$DATA/venv/bin/python"
export BUDDY_ONLINE="${BUDDY_ONLINE:-0}"
export BUDDY_MIC="${BUDDY_MIC:-0}"
export BUDDY_FULLSCREEN="${BUDDY_FULLSCREEN:-1}"
if [[ "${BUDDY_MOTION:-0}" = 1 ]]; then
  if [[ "${BUDDY_COMMISSIONED:-}" != "stand-checked" || -z "${BUDDY_SERIAL:-}" || ! -c "$BUDDY_SERIAL" ]]; then
    echo "Motion refused. Check the hardware guide, port and stand interlocks." >&2
    exit 2
  fi
fi
export BUDDY_MOTION="${BUDDY_MOTION:-0}"
export ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST
if [[ ! -f "$DATA/ros_ws/install/setup.bash" ]]; then
  echo "Run bash scripts/install_pi.sh first." >&2
  exit 2
fi
if [[ -f "$DATA/ros_ws/install/PROFILE_MINIMAL" ]]; then
  export BUDDY_MIC=0 BUDDY_MOTION=0 BUDDY_ONLINE=0
fi
source /opt/ros/jazzy/setup.bash
source "$DATA/venv/bin/activate"
source "$DATA/ros_ws/install/setup.bash"
exec ros2 launch buddy_robot buddy.launch.py "$@"
