#!/usr/bin/env bash
# PC 2: the team's laptop stack (scripts/laptop.sh, same image and launch), plus the
# turn shapes of the crossing in use for the map-free V2R/V2L runs.
#   bash scripts/run_junction_pc.sh [calib.yaml] [board|tape|"right=r,lead;left=r,lead"] [exit_m]
#   board (default): the printed board's junction, our (inner) approach lane, measured
#                    from the camera on the guide dashes (2026-12-11 videos, circle fit of
#                    the inner and outer guide line of each turn):
#                    right lane-centre r 0.51 from 0.05 m past the stop line's near edge,
#                    left r 0.35 from 0.07 m (the team map's 0.2475 / 0.2925 turned too tight)
#   map:             the team map values (maps/amode_map/f17_roads.py)
#   tape:            the T2 tape road of amode-testroads page 2 (right 0.25, left 0.45)
#   exit_m (1.5):    lane keeping after the turn before the run ends by itself; before
#                    that the robot stops 30 mm before the next stop line in the exit lane
#                    (AMODE_STOP_AFTER_TURN=1), or goal_stop stops it on the clicked point
# Turns are measured live by default: each frame the camera's guide dashes are fitted
# (turns_patch/amode_live_turns.py) and the turn uses that radius; the values above are
# only the fallback when no guides are seen (AMODE_LIVE_TURNS=0 turns the live part off).
# No repository file is changed: ~/amode_pc/turns_patch/sitecustomize.py patches
# amode_drive.junction (TURNS, JunctionConfig defaults) inside the container.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
BD=${AMODE_BASIC_DRIVE:-$(cd "$HERE/../../basic_drive" && pwd)}
CALIB=$(realpath "${1:-$HOME/calib/pinky_de7b.yaml}")
case "${2:-board}" in
  board) TURNS='right=0.51,0.05;left=0.35,0.07' ;;
  map)   TURNS='right=0.2475,-0.0075;left=0.2925,0.1425' ;;
  tape)  TURNS='right=0.25,0.01;left=0.45,0.01' ;;
  *)     TURNS=$2 ;;
esac
EXIT_M=${3:-1.5}
PATCH=${AMODE_PATCH:-$(cd "$HERE/../turns_patch" && pwd)}
DOMAIN=${ROS_DOMAIN_ID:-30}
IMAGE=${AMODE_VISION_IMAGE:-amode-lane-v4:jazzy-cpu}
MAPS=$(cd "$BD/../../../../../maps" && pwd)
[ -f "$PATCH/sitecustomize.py" ] || { echo "FAIL: missing $PATCH/sitecustomize.py" >&2; exit 1; }
PROFILE=/opt/amode_drive/config/fastdds_laptop.xml
echo "r6b left turn speed: ${AMODE_R6_TURN_SPEED:-0.07} m/s (predicted x${AMODE_R6_PREDICT_SHARE:-0.85})"
echo "turns: $TURNS   exit_m: $EXIT_M   calib: $CALIB   domain: $DOMAIN"
docker rm -f amode-drive >/dev/null 2>&1 || true
docker run --rm -it --name amode-drive --network host --ipc=host \
  -e ROS_DOMAIN_ID="$DOMAIN" \
  -e RMW_IMPLEMENTATION=rmw_fastrtps_cpp \
  -e FASTRTPS_DEFAULT_PROFILES_FILE=$PROFILE -e FASTDDS_DEFAULT_PROFILES_FILE=$PROFILE \
  -e AMODE_TURNS="$TURNS" -e AMODE_JUNCTION="exit_m=$EXIT_M" -e AMODE_STOP_AFTER_TURN=1 -e AMODE_LIVE_TURNS=${AMODE_LIVE_TURNS:-1} -e AMODE_R6_TURN_SPEED=${AMODE_R6_TURN_SPEED:-0.07} -e AMODE_R6_PREDICT_SHARE=${AMODE_R6_PREDICT_SHARE:-0.85} \
  -v "$BD":/opt/amode_drive:ro \
  -v "$MAPS":/opt/amode_maps:ro \
  -v "$PATCH":/opt/amode_patch:ro \
  -v "$CALIB":/opt/amode_calib.yaml:ro \
  "$IMAGE" \
  bash -c 'export PYTHONPATH=/opt/amode_patch:/opt/amode_drive:/opt/amode_maps:${PYTHONPATH:-}
    exec ros2 launch /opt/amode_drive/launch/brain.launch.py \
    calibration:=/opt/amode_calib.yaml scenario:=none'
