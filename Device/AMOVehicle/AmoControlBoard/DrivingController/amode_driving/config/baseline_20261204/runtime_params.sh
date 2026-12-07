#!/bin/bash
# 2026-12-04 주행 베이스라인 런타임 파라미터 (P-2 Nav2 active 후 실행, P-2 재시작 시 다시 적용)
source ~/amode_env.sh
ros2 param set /amcl alpha1 0.3
ros2 param set /amcl update_min_d 0.04
ros2 param set /amcl resample_interval 2
ros2 param set /amcl max_beams 120
ros2 param set /amcl laser_min_range 0.10
ros2 param set /controller_server FollowPath.use_collision_detection false
ros2 param set /controller_server FollowPath.max_allowed_time_to_collision_up_to_carrot 0.4
ros2 param set /local_costmap/local_costmap footprint "[[0.055,0.055],[0.055,-0.055],[-0.055,-0.055],[-0.055,0.055]]"
ros2 lifecycle get /controller_server
