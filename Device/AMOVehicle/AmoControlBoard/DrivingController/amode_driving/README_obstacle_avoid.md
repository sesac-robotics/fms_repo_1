# 장애물 회피 (`lane_avoid`) 사용법

차로 위에 서 있는 장애물을 같은 방향 공간으로 옆으로 비켜 지나간 뒤 원래 차로로 돌아오는 노드입니다.
비킬 수 없으면 멈춥니다. 기존 파일은 하나도 고치지 않았고, 새 파일만 추가했습니다.

- 검증 상태 (2026-12-08): ROS 통합 시뮬(MuJoCo + Nav2, 시험 맵)에서 회피 후 복귀 주행(확인 C)과
  회피 불가 시 정지(확인 D)를 확인했습니다. 실물 주행은 아직 확인하지 않았습니다.

## 1. 하는 일

| 순서 | 동작 | 로그 (lane_avoid 터미널) |
|---|---|---|
| 1 | `lane_planner`가 `/lane_goal`을 받아 원래 경로(`/lane_path`)로 주행 | `Lane path received: N points` |
| 2 | `/scan`에서 지도 벽이 아닌 점을 모아, 경로 앞 0.15~1.0 m 통로 안의 장애물을 확정 | |
| 3 | 옆으로 비키는 경로를 만들어 Nav2 `follow_path`에 직접 보냄. Nav2가 `lane_planner`의 주행을 끝냄(`lane_planner`에 `Finished status=6`) | `send: obstacle 0.55 m ahead, side ...: detour +0.155 m, clearance 0.020 m` |
| 4 | 장애물을 지나 원래 차로에 돌아오면 저장해 둔 목적지를 `/lane_goal`로 다시 발행. `lane_planner`가 이어받아 도착 | `handback: passed, back on lane at s 1.04` |
| - | 비킬 경로가 없으면 `follow_path` 주행을 취소하고 멈춤. 스스로 다시 출발하지 않음 | `cancel: ...: no detour, stopping` |

- 시작 로그: `lane_avoid ready: N lane edges, reverse=..., dry_run=...`
- 입력을 못 받고 있으면 5초마다 `Waiting for: ...` (무엇을 기다리는지 표시)
- `dry_run`이면 각 줄 끝에 `(dry_run: nothing sent)`가 붙고 로봇에 아무것도 보내지 않습니다.

### 구독 / 발행

| 종류 | 이름 | 용도 |
|---|---|---|
| 구독 | `/scan`, `/map`, TF `map → base_footprint` | 장애물 점, 지도 벽, 로봇 위치 |
| 구독 | `/lane_path`, `/lane_goal` | 원래 경로, 돌려줄 목적지 |
| 구독 | `follow_path/_action/status` | 주행 중인지 |
| 서비스 호출 | `/lane_planner/get_parameters` | 그래프 파일(`graph`)과 방향(`reverse_graph`)을 읽음 |
| 액션 | `follow_path` | 회피 경로 전송 |
| 서비스 호출 | `follow_path/_action/cancel_goal` | 정지 |
| 발행 | `/lane_avoid/path` | 회피 경로 (RViz 확인용, dry_run에서도 발행) |
| 발행 | `/lane_goal` | 원래 차로로 돌려줄 때 목적지 재발행 |

`lane_planner`가 먼저 떠 있어야 합니다(그래프 값을 거기서 읽습니다).

### 하지 않는 것 (범위 밖)

- 반대 방향 차로로 넘어가는 회피(역주행)는 절대 만들지 않습니다.
- 움직이는 장애물, 교차로 안 장애물, 다른 길로 재경로, 멈춘 뒤 기다렸다 재출발, 정지선 정지는 없습니다.
- 라이다 높이(바닥 위 약 12.5 cm)에 걸리지 않는 낮은 물체는 보지 못합니다.

## 2. 파일

| 파일 | 역할 |
|---|---|
| `amode_driving/lane_avoid_node.py` | ROS 노드 (구독·발행·액션) |
| `amode_driving/avoid_core.py` | 판단 순서 (ROS 없음) |
| `amode_driving/avoid_ros.py` | ROS 메시지 변환 |
| `amode_driving/obstacle_points.py` | 스캔 점에서 장애물 확정 |
| `amode_driving/detour_path.py` | 회피 경로 만들기 |
| `amode_driving/avoid_geometry.py` | 경로·지도·몸체 계산 |
| `amode_driving/avoid_state.py` | 상태(감시·회피·정지) |
| `config/obstacle_avoid.yaml` | 설정값 |
| `test/test_avoid_*.py`, `test_obstacle_points.py`, `test_detour_path.py`, `test_lane_avoid_node.py` | 테스트 |

## 3. 설정 (`config/obstacle_avoid.yaml`)

| 이름 | 기본값 | 뜻 |
|---|---|---|
| `dry_run` | `true` | true면 판단·로그·`/lane_avoid/path`만, 로봇에 명령 없음 |
| `period_s` | 0.1 | 판단 주기(초) |
| `scan_wait_s` | 2.0 | 스캔 시각의 TF를 기다리는 한도(초) |
| `wall_gap_m` | 0.05 | 지도 벽에서 이 안의 점은 벽으로 봄 |
| `near_m` / `look_m` | 0.15 / 1.0 | 경로 앞쪽으로 보는 범위 |
| `corridor_half_m` | 0.115 | 통로 반폭 |
| `min_hits` / `confirm_scans` | 3 / 2 | 칸을 쓰는 데 필요한 스캔 수 / 확정에 필요한 연속 스캔 수 |
| `body_half_m` | 0.055 | 몸체 반폭. RPP footprint와 같은 값, 바꾸지 말 것 |
| `obstacle_pad_m` | 0.03 | 바퀴 보정(라이다에 안 보이는 바퀴 몫) |
| `margin_m` / `wall_margin_m` | 0.01 / 0.01 | 장애물 / 지도 벽과의 여유 |
| `target_m` | 0.03 | 여유가 이만큼 남으면 덜 비키는 쪽 선택 |
| `opposing_reach_m` | 0.10 | 몸체 꼭짓점이 반대 방향 차로에서 떨어질 거리 |
| `offset_max_m` | 0.25 | 옆으로 비키는 한도 |
| `ramp_m` | 0.25 | 원래 차로로 돌아오는 길이 |
| `rebuild_period_s` / `max_builds` | 0.5 / 6 | 회피 경로 다시 만드는 간격 / 장애물 하나당 횟수 한도 |

값을 한 번만 바꿔 띄우려면 실행 명령 끝에 `-p 이름:=값`을 붙입니다.

## 4. 실행 명령

```bash
python3 -m amode_driving.lane_avoid_node --ros-args --params-file $(ros2 pkg prefix amode_driving)/share/amode_driving/config/obstacle_avoid.yaml
```

- 실제로 명령을 보내려면 끝에 `-p dry_run:=false`
- 시뮬에서는 끝에 `-p use_sim_time:=true`

## 5. 실물 사용 (아직 실물 미검증, 아래 6절 주의 먼저 읽을 것)

베이스라인(`config/baseline_20261204/start_baseline.sh`)을 띄우고 RViz에서 초기 위치를 준 뒤, 터미널을 하나 더 열어 `lane_avoid`만 추가로 띄웁니다. 베이스라인 스크립트와 값은 그대로 둡니다.

### 5-1. 미리 보기 (로봇 정지 상태, 먼저 할 것)

`lane_avoid`만 dry_run으로 두어도 `lane_planner`는 실제로 주행합니다. 로봇을 세워 둔 채 보려면 `lane_planner`도 dry_run으로 다시 띄웁니다.

#### 터미널 A (Pinky): lane_planner를 dry_run으로 다시 띄움 (계속 켜 둠)

tmux 세션 `amode`의 P5 창에서 Ctrl+C로 끈 뒤 같은 창에서 실행합니다.

```bash
source ~/amode_env.sh
ros2 run amode_driving lane_planner --ros-args --params-file ~/baseline_20261204/params/lane_planner.yaml -p dry_run:=true
```

#### 터미널 B (Pinky): lane_avoid 미리 보기 (계속 켜 둠)

```bash
source ~/amode_env.sh
python3 -m amode_driving.lane_avoid_node --ros-args --params-file $(ros2 pkg prefix amode_driving)/share/amode_driving/config/obstacle_avoid.yaml
```

RViz에서 **Add → By topic → `/lane_avoid/path` → Path**를 추가하고 목적지를 줍니다. 볼 것:

- 장애물이 없는데 `send`나 `cancel`이 나오지 않는지 (오감지)
- 장애물을 두었을 때 `send`의 거리·방향이 실제와 맞는지, RViz의 경로가 벽과 장애물에서 떨어져 있는지

### 5-2. 실제 주행

터미널 A를 Ctrl+C로 끄고 `-p dry_run:=true` 없이 다시 띄웁니다. 터미널 B는 Ctrl+C로 끄고 아래로 다시 띄웁니다.

#### 터미널 B (Pinky): lane_avoid 주행 (계속 켜 둠)

```bash
source ~/amode_env.sh
python3 -m amode_driving.lane_avoid_node --ros-args --params-file $(ros2 pkg prefix amode_driving)/share/amode_driving/config/obstacle_avoid.yaml -p dry_run:=false
```

끄면 회피 기능만 사라지고 베이스라인 주행은 그대로입니다. 급할 때는 베이스라인의 `stop_baseline.sh`를 씁니다.

## 6. 실물 주의

| 항목 | 내용 |
|---|---|
| 정지 확인 | 회피 불가 시 정지(`cancel_goal`)는 시뮬 확인 D에서 통과. 실물에서는 미확인이므로 첫 시험은 손으로 바로 세울 수 있게 준비 |
| 10 cm 안쪽 스캔 점 | 베이스라인은 AMCL·코스트맵에서 0.10 m 안쪽 점을 버리지만 `lane_avoid`에는 최소 거리 필터가 없음. 로봇 자기 몸이 스캔에 잡히면 오감지 가능. 미리 보기에서 장애물 없이 `send`/`cancel`이 나오는지 확인 |
| 벽 여유와 AMCL | 벽 여유가 1 cm라 AMCL 위치 오차가 그보다 크면 벽에 닿을 수 있음. 좁은 곳에서는 `wall_margin_m`을 키우면 회피 대신 정지가 늘어남 |
| Pinky 계산 속도 | 0.1초마다 판단. Pinky에서 느리면 `period_s`를 키우거나 PC에서 실행 |
| 차선 보정(vision shift) | 원래 차로로 돌려준 뒤 `lane_planner`의 차선 보정은 0부터 다시 시작 |
| 트랙 v3.1 | 반대 방향 차로가 0.19~0.20 m 옆이라 대부분 회피 대신 정지. 회피 시험은 시험 길(`config/maps/test_map`, `config/lane_graph.geojson`)에서 |

## 7. ROS 통합 시뮬 (MuJoCo, 시험 맵)

필요한 것: `~/amode_ws`에 `pinky_mujoco`(바퀴 원통 패치 적용)·`pinky_navigation`·`amode_driving` 빌드, 장애물 세계 파일 두 개(`~/Downloads`).

- `test_map_world_obstacle.yaml`: 회피 가능한 자리의 장애물 (지도 (0.782, 2.131))
- `test_map_world_obstacle_blocked.yaml`: 회피 불가 자리의 장애물 (지도 (1.044, 1.386))

### 확인 C: 회피

#### 터미널 1: 시뮬레이터 (계속 켜 둠)

```bash
source /opt/ros/jazzy/setup.bash
source ~/amode_ws/install/setup.bash
ls ~/Downloads/test_map_world_obstacle.yaml && ros2 launch pinky_mujoco launch_sim.launch.py world:=$HOME/Downloads/test_map_world_obstacle.yaml camera:=false
```

#### 터미널 2: Nav2 (계속 켜 둠)

```bash
source /opt/ros/jazzy/setup.bash
source ~/amode_ws/install/setup.bash
python3 -c "from pathlib import Path; from ament_index_python.packages import get_package_share_directory as s; from amode_driving.nav2_params import build_params_file as b; print(b(Path(s('pinky_navigation'))/'params'/'nav2_params.yaml', Path(s('amode_driving'))/'config'/'amode_nav2_overrides.yaml', Path('/tmp/amode_nav2.yaml')))" && ros2 launch pinky_navigation gz_bringup_launch.xml map:=$(ros2 pkg prefix amode_driving)/share/amode_driving/config/maps/test_map/map.yaml params_file:=/tmp/amode_nav2.yaml use_composition:=False
```

#### 터미널 3: RViz (계속 켜 둠)

```bash
source /opt/ros/jazzy/setup.bash
source ~/amode_ws/install/setup.bash
rviz2 -d $(ros2 pkg prefix amode_driving)/share/amode_driving/config/amode.rviz --ros-args -p use_sim_time:=true
```

#### 터미널 4: 런타임 값 8개와 초기 위치 (한 번 실행, Nav2가 다 뜬 뒤)

```bash
source /opt/ros/jazzy/setup.bash
source ~/amode_ws/install/setup.bash
ros2 lifecycle get /controller_server && ros2 lifecycle get /amcl && ros2 param set /amcl alpha1 0.3 && ros2 param set /amcl update_min_d 0.04 && ros2 param set /amcl resample_interval 2 && ros2 param set /amcl max_beams 120 && ros2 param set /amcl laser_min_range 0.10 && ros2 param set /controller_server FollowPath.use_collision_detection false && ros2 param set /controller_server FollowPath.max_allowed_time_to_collision_up_to_carrot 0.4 && ros2 param set /local_costmap/local_costmap footprint "[[0.055,0.055],[0.055,-0.055],[-0.055,-0.055],[-0.055,0.055]]" && ros2 topic pub -1 /initialpose geometry_msgs/msg/PoseWithCovarianceStamped "{header: {frame_id: map}, pose: {pose: {position: {x: 0.2, y: 2.27}, orientation: {w: 1.0}}, covariance: [0.25,0,0,0,0,0, 0,0.25,0,0,0,0, 0,0,0,0,0,0, 0,0,0,0,0,0, 0,0,0,0,0,0, 0,0,0,0,0,0.0685]}}"
```

#### 터미널 5: lane_planner (계속 켜 둠)

```bash
source /opt/ros/jazzy/setup.bash
source ~/amode_ws/install/setup.bash
ros2 run amode_driving lane_planner --ros-args -p dry_run:=false -p start_max_dist:=0.30 -p use_sim_time:=true
```

#### 터미널 6: lane_avoid (계속 켜 둠)

```bash
source /opt/ros/jazzy/setup.bash
source ~/amode_ws/install/setup.bash
python3 -m amode_driving.lane_avoid_node --ros-args --params-file $(ros2 pkg prefix amode_driving)/share/amode_driving/config/obstacle_avoid.yaml -p use_sim_time:=true -p dry_run:=false
```

#### 터미널 4: 목적지 (한 번 실행, 터미널 5와 6이 뜬 뒤)

```bash
source /opt/ros/jazzy/setup.bash
source ~/amode_ws/install/setup.bash
ros2 topic pub -1 -w 2 /lane_goal geometry_msgs/msg/PoseStamped "{header: {frame_id: map}, pose: {position: {x: 1.019, y: 1.201}, orientation: {z: -0.7409, w: 0.6716}}}"
```

기대 순서: 터미널 6 `send` → 터미널 5 `Finished status=6` → 터미널 6 `handback` → 터미널 5 `Path ... m`, `Finished status=4`. 로봇이 장애물에 닿지 않고 지나가 목적지에 섭니다.

미리 보기만 하려면 터미널 5를 `-p dry_run:=true`로, 터미널 6을 `-p dry_run:=false` 없이 띄웁니다. 로봇은 움직이지 않고 `send ... (dry_run: nothing sent)`와 RViz의 `/lane_avoid/path`만 나옵니다.

### 확인 D: 회피할 수 없으면 멈춤

터미널 1, 2, 5, 6을 Ctrl+C로 끄고, 터미널 1만 아래로 바꿔 같은 순서로 다시 실행합니다(터미널 2 → 터미널 4 런타임 값·초기 위치 → 5 → 6 → 터미널 4 목적지).

#### 터미널 1: 시뮬레이터, 회피 불가 세계 (계속 켜 둠)

```bash
source /opt/ros/jazzy/setup.bash
source ~/amode_ws/install/setup.bash
ls ~/Downloads/test_map_world_obstacle_blocked.yaml && ros2 launch pinky_mujoco launch_sim.launch.py world:=$HOME/Downloads/test_map_world_obstacle_blocked.yaml camera:=false
```

기대: 터미널 6에 `cancel: ...: no detour, stopping`이 나오고 로봇이 장애물 앞에서 멈춘 뒤 다시 출발하지 않습니다. 그 전에 `send`가 한 번 나올 수 있습니다.

2026-12-08 실행 결과: `send`(0.58 m 앞) → `lane_planner` `Finished status=6` → `cancel: obstacle 0.26 m ahead, side -0.044..+0.027 m: no detour, stopping` → 정지, 재출발 없음.

## 8. 테스트

```bash
cd ~/fms_repo_1/Device/AMOVehicle/AmoControlBoard/DrivingController/amode_driving && python3 -m pytest -q test
```

## 9. 문제가 생기면

| 증상 | 확인 |
|---|---|
| 목적지를 보내도 조용함 | `Waiting for: ...` 줄에 빠진 입력이 나옴. 목적지는 `lane_planner`와 `lane_avoid`가 둘 다 뜬 뒤에 `-w 2`를 붙여 보냄 |
| `Waiting for lane_planner`에서 멈춤 | `lane_planner`가 떠 있는지 (`ros2 node list`) |
| `FollowPath rejected` | Nav2 `controller_server`가 active인지 (`ros2 lifecycle get /controller_server`) |
| 장애물이 없는데 `send`/`cancel` | 6절의 10 cm 안쪽 점, 지도와 실제 벽의 차이(`wall_gap_m`) |
