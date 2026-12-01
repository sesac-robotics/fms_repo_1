# amode_driving

AMoDE Pinky Pro 주행 패키지입니다. IMU 안전 드라이버, EKF(바퀴 + IMU), Nav2(AMCL + RPP) 설정,
차선 그래프 경로 생성기(`lane_planner`)를 담고 있습니다.

> 현재 결과는 **시험 맵**에서 Pinky 1대로 얻은 것입니다. 최종 트랙 지도와 4대 동시 주행은 아직 검증하지 않았습니다.

## 구성

| 실행 이름 | 역할 |
|---|---|
| `bno055_node` | BNO055 IMU. 소프트웨어 리셋 없이 설정하고, 자이로를 rad/s로 `imu_raw`에 발행. 값이 멈추면 발행 중단 후 재설정 |
| `wheel_odom_cov` | `/wheel/odom`에 공분산을 붙여 `/wheel/odom_cov`로 재발행 (기본 구동은 공분산이 0) |
| `lane_planner` | 현재 위치에서 RViz 목적지(`/lane_goal`)까지 차선 중앙선만 따라가는 경로를 만들고 FollowPath로 주행. 경로에서 5 cm 넘게 0.5초 벗어나면 정지 |

## 설치 (Pinky)

```bash
sudo apt install python3-smbus2 ros-jazzy-robot-localization
mkdir -p ~/amode_ws/src && cd ~/amode_ws/src
git clone --filter=blob:none --sparse https://github.com/sesac-robotics/fms_repo_1.git
cd fms_repo_1 && git sparse-checkout set Device/AMOVehicle/AmoControlBoard/DrivingController
cd ~/amode_ws && colcon build --symlink-install
```

## 주요 파라미터 (`lane_planner`)

| 이름 | 기본값 | 뜻 |
|---|---|---|
| `dry_run` | `true` | `true`면 경로만 표시하고 주행하지 않음 |
| `reverse_graph` | `true` | 그래프 방향을 뒤집어 읽음 (AMoDE 기준: 왼쪽 위 → 아래) |
| `start_max_dist` / `goal_max_dist` | 0.10 / 0.15 m | 출발점·목적지를 차선에 붙일 수 있는 최대 거리 |
| `xte_warn` / `xte_stop` | 0.03 / 0.05 m | 경로 이탈 경고·정지 기준 |

## 시험

```bash
python3 -m pytest -q test
```

ROS와 하드웨어 없이 그래프 계산과 IMU 데이터 해석을 시험합니다.

## 알려진 한계

- 충돌 감지와 장애물 정지가 꺼져 있습니다 (시험 맵 벽 통로용 설정).
- 목적지 차선 구간의 시작 노드가 차선 변경 착지점보다 뒤에 있으면 경로를 못 찾을 수 있습니다.
