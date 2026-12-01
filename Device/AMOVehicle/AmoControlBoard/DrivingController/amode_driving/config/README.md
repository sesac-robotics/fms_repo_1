# config

| 파일 | 내용 |
|---|---|
| `amode_ekf.yaml` | robot_localization EKF. 바퀴 vx·vy·vyaw + IMU 자이로 vyaw만 사용 (IMU 각도 미사용) |
| `amode_nav2_overrides.yaml` | Pinky 기본 Nav2 설정에서 바꾼 값 34개와 지운 키 4개(keepout). launch 때 합쳐서 `/tmp/amode_nav2.yaml`로 씀 |
| `amode.rviz` | RViz. Map은 Transient Local, 2D Goal Pose는 `/lane_goal` |
| `lane_graph.geojson` | 차선 그래프 (노드 1172, 엣지 1202). 원본 방향은 "아래 입구 → 왼쪽 위". `lane_planner`가 기본으로 뒤집어 읽음 |
| `maps/test_map/` | 시험 맵 (151×110칸, 0.02 m). **최종 트랙 지도가 아님** |
