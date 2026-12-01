# AMoDE ROS environment. Copy to ~/amode_env.sh on each robot and PC, set
# AMODE_DOMAIN, then add this line at the END of ~/.bashrc:
#   [ -f ~/amode_env.sh ] && source ~/amode_env.sh  # AMoDE
# Keep the robot and the PC that talks to it on the same domain.

AMODE_DOMAIN=18  # one domain per robot when several robots run at once

source /opt/ros/jazzy/setup.bash
[ -f ~/pinky_pro/install/setup.bash ] && source ~/pinky_pro/install/setup.bash
[ -f ~/amode_ws/install/setup.bash ] && source ~/amode_ws/install/setup.bash

export ROS_DOMAIN_ID=$AMODE_DOMAIN
export RMW_IMPLEMENTATION=rmw_fastrtps_cpp
export ROS_AUTOMATIC_DISCOVERY_RANGE=SUBNET
# Clear settings from other projects that would block or mix traffic.
unset ROS_LOCALHOST_ONLY ROS_NAMESPACE ROS_STATIC_PEERS FASTRTPS_DEFAULT_PROFILES_FILE

alias amode_bringup='ros2 launch amode_driving amode_bringup.launch.xml'
alias amode_nav='ros2 launch amode_driving amode_nav.launch.py'
alias amode_lane='ros2 run amode_driving lane_planner --ros-args -p dry_run:=true'
alias amode_log='ros2 run amode_driving pose_logger'
alias amode_rviz='rviz2 -d $(ros2 pkg prefix amode_driving)/share/amode_driving/config/amode.rviz'

[[ $- == *i* ]] && echo "[AMoDE] ROS_DOMAIN_ID=$ROS_DOMAIN_ID"
