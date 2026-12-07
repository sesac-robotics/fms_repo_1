#!/bin/bash
# 주행 전 점검: 이전 실행이 남긴 프로세스와 토픽 중복 발행을 찾는다.
# 사용법
#   preflight.sh           터미널 올리기 전: 남은 ROS 프로세스 확인 (읽기만)
#   preflight.sh --kill    남은 프로세스 종료 (Ctrl+C와 같은 신호 → 5초 뒤 강제) + ros2 daemon 재시작
#   preflight.sh --topics  터미널 다 올린 뒤: 주요 토픽 발행자 수 확인 (2개 이상이면 중복)
source ~/amode_env.sh > /dev/null
PAT='ros2 |/opt/ros/|amode_driving/lib|rpicam-vid|robot_localization|sllidar|pinky_bringup|nav2|component_container|rviz2'
list() { pgrep -af "$PAT" | grep -v -e preflight -e _ros2_daemon; }

case "$1" in
--topics)
  bad=0
  for t in /scan /imu_raw /imu_unbiased /wheel/odom /wheel/odom_cov /laser/odom /odom /cmd_vel_lk /lane_camera/compressed; do
    n=$(ros2 topic info "$t" 2>/dev/null | awk '/Publisher count/{print $3}')
    if [ -z "$n" ]; then echo "--  $t (토픽 없음)"
    elif [ "$n" -gt 1 ]; then echo "❌  $t 발행자 ${n}개 (중복)"; bad=1
    elif [ "$n" -eq 0 ]; then echo "⚠️  $t 발행자 0개"
    else echo "OK  $t"; fi
  done
  dup=$(ros2 node list 2> /dev/null | sort | uniq -d)
  if [ -n "$dup" ]; then echo "❌  같은 이름 노드 중복 (이전 실행이 남음):"; echo "$dup"; bad=1; fi
  echo "참고: /cmd_vel 발행 노드 (Nav2는 여러 개가 정상)"
  ros2 topic info /cmd_vel -v 2> /dev/null | awk '/Node name/{print "    " $3}' | sort | uniq -c
  [ $bad -eq 1 ] && echo "→ 중복 발행 있음: 모든 터미널 끄고 preflight.sh --kill 후 다시 올릴 것"
  exit $bad ;;
--kill)
  pids=$(list | awk '{print $1}')
  if [ -n "$pids" ]; then
    kill -INT $pids 2> /dev/null; sleep 5
    pids=$(list | awk '{print $1}')
    [ -n "$pids" ] && { kill -TERM $pids 2> /dev/null; sleep 2; }
  fi
  ros2 daemon stop > /dev/null 2>&1; ros2 daemon start > /dev/null 2>&1
  left=$(list)
  if [ -n "$left" ]; then echo "❌ 아직 남은 프로세스:"; echo "$left"; exit 1; fi
  echo "✅ 정리 완료 (ros2 daemon 재시작)"; exit 0 ;;
*)
  left=$(list)
  if [ -n "$left" ]; then echo "❌ 이전 실행이 남아 있음:"; echo "$left"; echo "→ preflight.sh --kill"; exit 1; fi
  echo "✅ 남은 ROS 프로세스 없음. 터미널을 올려도 된다"; exit 0 ;;
esac
