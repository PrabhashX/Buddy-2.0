#!/usr/bin/env bash
# Start a clean, isolated stationary ROS core and check messages in the same domain.
set -eo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DATA="${BUDDY_DATA:-$HOME/.local/share/buddy}"
source /opt/ros/jazzy/setup.bash
source "$DATA/venv/bin/activate"
source "$DATA/ros_ws/install/setup.bash"
export BUDDY_PYTHON="$DATA/venv/bin/python" BUDDY_MODELS="${BUDDY_MODELS:-$DATA/models}"
export ROS_DOMAIN_ID="${BUDDY_TEST_DOMAIN:-88}" ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST
export BUDDY_MOTION=0 BUDDY_ONLINE=0 BUDDY_MIC=0
export BUDDY_DATA="$(mktemp -d)"
echo "Temporary diagnostic directory: $BUDDY_DATA"
"$BUDDY_PYTHON" -c 'from buddy.ros_nodes import core_main;core_main()' > "$BUDDY_DATA/core.log" 2>&1 &
pid=$!
trap 'kill -TERM "$pid" 2>/dev/null || :; wait "$pid" 2>/dev/null || :' EXIT
"$BUDDY_PYTHON" "$ROOT/scripts/ros_smoke.py"
