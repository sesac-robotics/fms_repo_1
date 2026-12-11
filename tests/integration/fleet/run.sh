#!/usr/bin/env bash
# One local simulation. No classroom services or hardware connections.
set -eo pipefail
cd "$(dirname "$0")/../../.."
mc=Service/AMOMainServer/AmoMainControlService
drive=Equipment/AMOVehicle/AmoControlBoard/DrivingController/basic_drive
export ANDROID_HOME="${ANDROID_HOME:-$HOME/Android/Sdk}"
unset PYTHONPATH ROS_STATIC_PEERS ROS_DISCOVERY_SERVER
uv sync --project "$mc" --locked --quiet
uv sync --project UI/MainControllerPC/AMOAdmin --locked --quiet
source /opt/ros/jazzy/setup.bash
export PYTHONNOUSERSITE=1 ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST
colcon build --base-paths interfaces/amo_msgs --packages-select amo_msgs \
    --executor sequential --cmake-args -DPython3_EXECUTABLE=/usr/bin/python3
source install/local_setup.bash
export PYTHONPATH="$PWD/$mc/tests:$PWD/$drive:$PWD/maps:$PWD/UI/MainControllerPC/AMOAdmin:$PYTHONPATH"
export PYTHONPATH="$PWD/Service/WebServer/AmoWebService:$PWD/Service/AMOAIServer/AMOAIInterface:$PYTHONPATH"
# ROS needs distro PyYAML and NumPy. Prefer the locked environment for application imports.
"$mc/.venv/bin/python" -u -B -c '
import runpy,sys
sys.path.extend(["/usr/lib/python3/dist-packages","tests/integration/fleet"])
runpy.run_path("tests/integration/fleet/run.py",run_name="__main__")
'
