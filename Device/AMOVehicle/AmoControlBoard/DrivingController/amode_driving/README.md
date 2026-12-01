# amode_driving

AMoDE Pinky Pro의 주행 패키지입니다. 아래 기능을 한 패키지로 묶었습니다.

- IMU(BNO055) 안전 드라이버
- 바퀴 + IMU를 합치는 EKF
- Nav2(AMCL + RPP) 설정
- 차선 그래프로 경로를 만드는 `lane_planner`

> **현재 상태**
> - 시험 맵에서 Pinky 1대로만 검증했습니다. 최종 트랙 지도와 4대 동시 주행은 아직 검증하지 않았습니다.
> - 로봇을 움직이는 명령은 기본으로 꺼져 있습니다. `lane_planner`는 `dry_run:=false`를 직접 줄 때만 주행합니다.

## 1. 구성

| 실행 이름 | 하는 일 | 주요 토픽 |
|---|---|---|
| `bno055_node` | IMU를 리셋 없이 설정하고 자이로를 rad/s로 발행. 값이 멈추면 발행을 멈추고 다시 설정 | 발행 `/imu_raw` |
| `wheel_odom_cov` | 바퀴 odom에 공분산을 붙여 다시 발행 (기본 구동 드라이버는 공분산이 0) | `/wheel/odom` → `/wheel/odom_cov` |
| `lane_planner` | 현재 위치에서 RViz 목적지까지 차선 중앙선만 따라가는 경로를 만들고 Nav2 FollowPath로 주행. 경로에서 5 cm 넘게 0.5초 벗어나면 정지 | 구독 `/lane_goal`, 발행 `/lane_path` |
| `pose_logger` | map·odom 위치를 20 Hz로 CSV에 기록. 정확도 분석은 이 기록으로 함 | TF `map`·`odom` → `base_footprint` |

| launch 파일 | 실행 내용 |
|---|---|
| `amode_bringup.launch.xml` | 구동 + LiDAR + 배터리 + `bno055_node` + `wheel_odom_cov` + EKF. EKF가 `/odom`과 odom→base_footprint TF를 냄 |
| `amode_nav.launch.py` | Pinky 기본 Nav2 설정에 AMoDE 변경값을 합쳐 Nav2 실행 (5절) |

## 2. 준비물

- **Pinky:** Ubuntu 24.04, ROS 2 Jazzy, Pinky 기본 워크스페이스 `~/pinky_pro`
  - 필요한 패키지: `pinky_bringup`, `pinky_description`, `pinky_navigation`, `sllidar_ros2`
- **PC:** Ubuntu 24.04, ROS 2 Jazzy. RViz로 확인하는 용도입니다.

## 3. 설치

Pinky와 PC에서 똑같이 실행합니다. PC도 설치해야 `amode_rviz`가 패키지의 RViz 설정을 찾습니다.

```bash
sudo apt install python3-smbus2 ros-jazzy-robot-localization
mkdir -p ~/amode_ws/src && cd ~/amode_ws/src
git clone --filter=blob:none --sparse https://github.com/sesac-robotics/fms_repo_1.git
cd fms_repo_1 && git sparse-checkout set Device/AMOVehicle/AmoControlBoard/DrivingController
cd ~/amode_ws && colcon build --symlink-install
cp src/fms_repo_1/Device/AMOVehicle/AmoControlBoard/DrivingController/amode_driving/scripts/amode_env.example.sh ~/amode_env.sh
```

코드를 받아 다시 빌드할 때는 아래처럼 합니다.

```bash
cd ~/amode_ws/src/fms_repo_1 && git pull
cd ~/amode_ws && colcon build --symlink-install
```

## 4. 환경 설정 (ROS 도메인)

1. 지금 쓰는 도메인부터 확인합니다: `echo $ROS_DOMAIN_ID`
   - 확인 없이 번호를 바꾸면 다른 로봇과 섞이거나 내 로봇이 안 보입니다.
2. `~/amode_env.sh`의 `AMODE_DOMAIN`을 내 로봇 번호로 고칩니다. 로봇과 그 로봇을 보는 PC는 **같은 번호**여야 합니다.
3. `~/.bashrc` **맨 끝**에 아래 한 줄을 터미널에서 추가합니다.
   - Pinky의 `.bashrc` 중간에 있는 BLE 프로비저닝 도메인 줄은 건드리지 않습니다.
   - 맨 끝에서 불러오므로 이 파일의 값이 최종으로 적용됩니다.

   ```bash
   echo '[ -f ~/amode_env.sh ] && source ~/amode_env.sh  # AMoDE' >> ~/.bashrc
   ```

4. 새 터미널을 열어 `[AMoDE] ROS_DOMAIN_ID=<번호>`가 보이면 정상입니다.

`amode_env.sh`가 만드는 명령은 아래와 같습니다.

| 명령 | 내용 |
|---|---|
| `amode_bringup` | `ros2 launch amode_driving amode_bringup.launch.xml` |
| `amode_nav` | `ros2 launch amode_driving amode_nav.launch.py` |
| `amode_lane` | `lane_planner`를 `dry_run:=true`로 실행 (경로만 표시) |
| `amode_log` | `pose_logger` 실행 |
| `amode_rviz` | 패키지의 `amode.rviz`로 RViz 실행 (PC) |

## 5. 실행 순서

| 순서 | 위치 | 명령 | 확인할 것 |
|---|---|---|---|
| 1 | Pinky 터미널 1 | `amode_bringup` | 아래 "정상 동작 확인" |
| 2 | Pinky 터미널 2 | `amode_nav` | Nav2 노드가 모두 active |
| 3 | PC | `amode_rviz` → **2D Pose Estimate**로 실제 위치·방향 지정 | LiDAR 점이 지도 벽과 겹치는지 확대해서 확인 |
| 4 | Pinky 터미널 3 | `amode_log` | 홈 폴더에 `pose_log_HHMMSS.csv` 생성 |
| 5 | Pinky 터미널 4 | `amode_lane` → RViz **2D Goal Pose**로 목적지 지정 | 하늘색 경로(`/lane_path`)가 차선을 따라가는지 |
| 6 | Pinky 터미널 4 | `ros2 run amode_driving lane_planner --ros-args -p dry_run:=false` → 같은 목적지 다시 지정 | 종료 로그의 최대·RMS 이탈 |

- **목적지 지정:** 차선 위에 찍고, 화살표를 차선 진행 방향으로 둡니다. 방향이 90° 넘게 다르면 목적지 실패가 납니다.
- **출발 위치가 차선에서 멀 때:** 10 cm보다 멀면 `-p start_max_dist:=0.30`을 붙입니다.
- **bringup(1)을 다시 켰다면** Nav2(2)와 2D Pose Estimate(3)도 다시 합니다.
  - odom은 0부터 다시 시작하는데 AMCL은 예전 기준을 들고 있어 위치가 크게 어긋납니다.

### 정상 동작 확인 (bringup 후)

```bash
ros2 topic list | grep -E '/wheel/odom|/wheel/odom_cov|/imu_raw'   # 세 토픽이 모두 보여야 함
ros2 topic info /odom -v | grep 'Node name'                         # ekf_filter_node 하나만
ros2 topic hz /imu_raw                                              # 약 100 Hz
```

`/odom` 발행자가 둘이면 위치가 두 값을 번갈아 오갑니다. 다른 bringup이 떠 있는지, 도메인이 섞였는지 확인합니다.

### 비상 정지

`lane_planner`를 Ctrl+C로 꺼도 **이미 보낸 FollowPath는 계속 실행됩니다**. Nav2 터미널(2)에서 Ctrl+C 하거나 로봇을 들어 올립니다.

## 6. 설정

### lane_planner 파라미터

`--ros-args -p 이름:=값`으로 바꿉니다.

| 이름 | 기본값 | 뜻 |
|---|---|---|
| `dry_run` | `true` | `true`면 경로만 표시하고 주행하지 않음 |
| `graph` | 패키지 `config/lane_graph.geojson` | 차선 그래프 파일 |
| `reverse_graph` | `true` | 그래프 방향을 뒤집어 읽음. AMoDE 기준 방향은 왼쪽 위 → 아래. 그래프 파일이 고쳐지면 `false` |
| `start_max_dist` / `goal_max_dist` | 0.10 / 0.15 m | 출발점·목적지를 차선에 붙일 수 있는 최대 거리 |
| `start_heading_tol_deg` / `goal_heading_tol_deg` | 60 / 90° | 차선 방향과 허용하는 최대 각도 차이 |
| `lane_change_penalty` | 0.30 m | 차선 변경 엣지에 더하는 비용 (필요할 때만 변경) |
| `step` | 0.02 m | 경로 점 간격 |
| `xte_warn` / `xte_stop` / `xte_stop_time` | 0.03 m / 0.05 m / 0.5 s | 경로 이탈 경고, 정지 기준과 지속 시간 |

### Nav2 설정

- `config/amode_nav2_overrides.yaml`에는 Pinky 기본 Nav2 설정에서 **바꾼 값과 지운 키(keepout 필터)만** 있습니다.
- `amode_nav`를 실행할 때마다 `pinky_navigation`의 기본값과 합쳐 `/tmp/amode_nav2.yaml`을 만들고 그 파일로 Nav2를 띄웁니다.
- Pinky 기본값이 바뀌어 지울 키를 못 찾으면 경고 로그만 남기고 계속 실행합니다.
- 다른 설정 파일을 쓰려면 `amode_nav params_file:=/경로/파일.yaml`, 다른 지도를 쓰려면 `map:=/경로/map.yaml`을 붙입니다.

### pose_logger

기록 위치를 바꾸려면 `ros2 run amode_driving pose_logger --ros-args -p output_dir:=/경로`를 씁니다. 기본은 홈 폴더입니다.

## 7. 문제 해결

| 증상 | 원인과 해결 |
|---|---|
| 위치가 튀거나 다른 로봇이 보임, 내 노드가 안 보임 | 터미널마다 도메인이 다름. 모든 터미널에서 `echo $ROS_DOMAIN_ID` 확인 |
| `/imu_raw` 데이터 없음, IMU 응답 없음 | 기존 IMU 노드(시작 시 리셋)를 같이 실행함. 함께 실행하지 말고, 이미 멈췄다면 전원을 완전히 껐다 켬 |
| RViz에 지도가 안 보임 | Map 표시의 Durability가 Transient Local이어야 함 (`amode_rviz`는 이미 설정됨) |
| 목적지를 찍었는데 Nav2가 다른 경로로 주행 | RViz 목표 토픽이 `/goal_pose`임. `lane_planner`는 `/lane_goal`을 씀 (`amode_rviz`는 이미 설정됨) |
| 출발 실패 | 로봇이 그래프 끝에 있거나 방향이 반대. 로봇을 차선 위, 진행 방향으로 놓음 |
| 목적지 실패 | 화살표 방향이 차선 방향과 90° 넘게 다름 |
| Nav2 실행 시 keepout 관련 경고 | Pinky 기본 Nav2 설정이 바뀜. `config/amode_nav2_overrides.yaml`의 `delete` 목록을 확인 |

## 8. 개발과 시험

패키지 폴더에서 실행합니다. 포맷과 린트는 패키지의 `ruff.toml`을 따릅니다. 테스트는 ROS와 하드웨어 없이 그래프 계산, IMU 데이터 해석, Nav2 설정 합치기를 확인합니다.

```bash
ruff format --check . && ruff check .
python3 -m pytest -q test
```

Nav2 설정 전체 비교 테스트는 기준 파일 두 개가 있을 때만 실행됩니다. 없으면 건너뜁니다.

```bash
AMODE_NAV2_DEFAULTS=~/amode_ref/pinky_default_nav2.yaml \
AMODE_NAV2_EXPECTED=~/amode_ref/amode_nav2.expected.yaml \
python3 -m pytest -q test
```

저장소 규칙상 직접 쓴 소스 파일은 200줄 이하입니다. 저장소 루트에서 `python3 tests/integration/check_source_lines.py`로 확인합니다.

## 9. 알려진 한계

- 충돌 감지와 장애물 정지가 꺼져 있습니다 (시험 맵 벽 통로용 설정).
- 목적지 차선 구간의 시작 노드가 차선 변경 착지점보다 뒤에 있으면 경로를 못 찾을 수 있습니다.
- 차선 그래프는 원본 방향을 뒤집어 읽습니다 (`reverse_graph`). 그래프 파일 수정 여부는 작성자와 확인 중입니다.
- 시험 맵(`config/maps/test_map/`)은 최종 트랙 지도가 아닙니다.
- 관련 시험 기록은 Confluence 주행 · 경로 폴더(페이지 2555930)에 있습니다.
