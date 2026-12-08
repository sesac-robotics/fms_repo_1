#!/bin/bash
# 베이스라인 주행 스택을 tmux 세션 "amode" 하나로 띄운다.
# 보기: tmux attach -t amode (창 이동 Ctrl+b n / 나오기 Ctrl+b d)   끄기: stop_baseline.sh
source ~/amode_env.sh > /dev/null
command -v tmux > /dev/null || { echo "❌ tmux 없음 → sudo apt install -y tmux"; exit 1; }
B=~/baseline_20261204; M=$HOME/maps; S=amode
$B/preflight.sh || { echo "→ 먼저 $B/preflight.sh --kill"; exit 1; }
tmux has-session -t $S 2> /dev/null && { echo "tmux 세션 $S 가 이미 있음 → stop_baseline.sh"; exit 1; }
run() { tmux new-window -t $S -n "$1"; tmux send-keys -t "$S:$1" "source ~/amode_env.sh; $2" C-m; }
wait_active() {
  for i in $(seq 1 45); do ros2 lifecycle get "/$1" 2> /dev/null | grep -q '^active' && return 0; sleep 2; done
  echo "❌ $1 가 active 가 안 됨"; return 1
}

tmux new-session -d -s $S -n P1
tmux send-keys -t $S:P1 "source ~/amode_env.sh; ros2 launch amode_driving amode_bringup.launch.xml drive_topic:=/cmd_vel_lk" C-m
echo "P-1 bringup 시작. IMU 바이어스를 잡는 동안 로봇을 움직이지 말 것"; sleep 15
run P2 "ros2 launch amode_driving amode_nav.launch.py map:=$M/track_slam_v2.yaml"
wait_active controller_server || exit 1
wait_active amcl || exit 1
$B/runtime_params.sh
run P7 "ros2 run amode_driving lane_keeper --ros-args -p enabled:=false"
run P9 "ros2 run amode_driving lane_camera --ros-args -p fps:=6"
run P6 "ros2 run amode_driving lane_paint --ros-args -p calibration:=$M/pinky_de7b.yaml -p image_topic:=/lane_camera/compressed"
run P3 "ros2 run nav2_map_server map_server --ros-args -r __node:=lane_map_server -p topic_name:=lane_map -p yaml_filename:=$M/lanes_overlay_slamv2.yaml"
for i in $(seq 1 20); do ros2 node list 2> /dev/null | grep -qx /lane_map_server && break; sleep 1; done
ros2 lifecycle set /lane_map_server configure; ros2 lifecycle set /lane_map_server activate
run P5 "ros2 run amode_driving lane_planner --ros-args --params-file $B/params/lane_planner.yaml"
run AV "python3 -m amode_driving.lane_avoid_node --ros-args --params-file \$(ros2 pkg prefix amode_driving)/share/amode_driving/config/obstacle_avoid.yaml"  # 장애물 회피 (끄려면 obstacle_avoid.yaml 의 dry_run: true)
sleep 10; $B/preflight.sh --topics
echo "✅ 준비 완료 → PC RViz에서 2D Pose Estimate, 그다음 목표 지정"
