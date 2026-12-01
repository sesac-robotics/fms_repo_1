# 실물 GeoJSON 그래프 추종 시험

도면에서 만든 차선 GeoJSON을 실물 Pinky에 적용한 수동 초기 자세 기반 주행 구성입니다.
RViz에서 초기 위치·방향을 지정하고 목적지를 선택하면 기존 유향 그래프를 따라 주행합니다.
[실물 검증 및 활용 계획](https://k8c1.atlassian.net/wiki/spaces/K8C1sesac/pages/17825825)

## 포함 범위

- `src/amode_manual_trial`: 실물 주행에 사용한 Route Server·RPP·RViz 입력·센서 감시·베이스 watchdog 코드.
- `src/amode_driving`: 실물에서 사용한 BNO055, 바퀴 공분산, EKF 설정만 담은 의존 패키지.
- `maps/amode_20261201`: 실제 사용한 GeoJSON·대응 JSON·도로 마스크·좌표 정보·Nav2 기준 설정.
- `SOURCE_MANIFEST.json`: 로봇 설치본과 일치하는 런타임 파일 SHA-256 및 포장 변경 내역.
- 관련 단위 테스트. 웹 GUI와 시뮬레이션 프로그램, 기기별 DDS 설정, 로그·빌드 결과는 포함하지 않습니다.

런타임 Python·launch·RViz·EKF 파일 31개는 설치된 로봇 코드와 SHA-256이 같습니다.
배포 메타데이터에서는 웹 자산을 제외하고 센서 의존성을 최소 구성으로 묶었습니다.
두 테스트의 지도 검색 경로만 이 폴더 구조에 맞췄습니다. 주행 알고리즘은 수정하지 않았습니다.
동일 파일 안에 공통·일반 모드 코드가 남아 있어도 이번 실물 검증 범위는 `direct_trial=true`입니다.

## 검증한 동작

- 수동 초기 위치 등록 → GeoJSON 유향 경로 생성 → 실물 추종 → 제어기 목표 도달 판정.
- 3,699개 노드, 3,721개 유향 간선과 원본 운행시간 비용 유지.
- 바퀴 오도메트리와 IMU Z축 각속도를 EKF로 융합. IMU 절대 yaw는 사용하지 않습니다.
- LiDAR는 local costmap·충돌 감시·정지에 사용하며 SLAM·AMCL 위치 보정에는 사용하지 않습니다.
- 선속도 상한 0.05m/s, 각속도 상한 0.6rad/s. 충돌·센서·명령·heartbeat 단절 정지 유지.

임의 시작점 합류, 장애물 우회·복귀, 전 구간 성공률, 교통 규칙 전체 준수는 이번 결과에 포함하지 않습니다.
정확한 실측 종점 오차·반복 성공률도 아직 측정하지 않았습니다.

## 환경과 빌드

Ubuntu 24.04, ROS 2 Jazzy, Python 3.12 및 기존 Pinky 하드웨어 작업 공간이 필요합니다.
Pinky vendor 패키지, `sllidar_ros2`, `pinky_description`, `robot_localization`, Nav2 Route Server·controller·
velocity smoother·collision monitor·lifecycle manager, NumPy·SciPy·Pillow·PyYAML·smbus2·Dynamixel SDK가 필요합니다.
로봇 모터와 LiDAR 직렬 장치는 다른 bringup·teleop과 중복 실행하지 않습니다.

이 폴더는 기존 `amode_driving` 뼈대 안에 있습니다. 전체 저장소 루트의 자동 탐색에 의존하지 않고
반드시 이 번들의 `src`를 명시합니다. 아래의 `amode_driving`은 원본 뼈대와 이름이 같으므로
두 소스를 한 번에 빌드 대상으로 지정하지 않습니다.

```bash
# 이 README가 있는 real_graph_trial 폴더에서 실행
source /opt/ros/jazzy/setup.bash
source ~/pinky_pro/install/setup.bash
colcon build --base-paths "$PWD/src" --packages-select amode_driving amode_manual_trial
source install/setup.bash
```

## 수동 초기 자세 시험

PC와 로봇의 ROS 도메인·DDS 설정을 일치시키세요. 기기별 IP나 DDS 프로필은 포함하지 않습니다.
`track_map`이 도면 기준 좌표계이며, 로봇을 실제 차선에 놓은 후 초기 자세를 입력합니다.
이 구성은 새 SLAM이나 시뮬레이터를 실행하지 않습니다.

```bash
# 로봇: 기본값은 실제 모터 명령을 차단한 경로 미리보기
ros2 launch amode_manual_trial manual_trial.launch.py \
  maps_dir:="$PWD/maps/amode_20261201" \
  hardware_bringup:=true direct_trial:=true motion_enabled:=false
```

실제 주행을 선택할 때만 `motion_enabled:=true`로 실행합니다. 초기 자세와 새 목적지를 주기 전에는
주행하지 않습니다. 기본 bringup이 이미 켜져 있다면 먼저 종료해야 합니다.
`nav2_simulation_reference.yaml`은 실물 주행 설정을 만들 때 읽는 기준 데이터이며,
`nav_config.py`가 실시간 센서·저속·충돌 검사 설정으로 바꿉니다. 시뮬레이터 의존성은 없습니다.

PC에서는 해당 RViz 설정 파일을 사용합니다. 로봇 모델 메시를 표시하려면 PC에도 Pinky description이 필요합니다.

```bash
rviz2 -d src/amode_manual_trial/config/manual_trial.rviz
```

1. `Fixed Frame`을 `track_map`으로 확인합니다.
2. 정지 상태에서 **2D Pose Estimate**로 실제 위치를 누르고 로봇의 앞쪽 방향으로 드래그합니다.
3. 초기 자세가 반영된 뒤 **2D Goal Pose**로 목적지를 지정합니다.
4. 초록 경로는 `/amode/lane_path`, 상태는 `/amode/trial_status`입니다.

로봇 실행 터미널의 `Ctrl+C`로 종료합니다. 별도 정지 요청은 동일 도메인에서
`ros2 run amode_manual_trial trial_stop`을 사용합니다. 센서 단절 등으로 취소된 목표는 자동 재실행하지 않습니다.
로봇을 들어 옮기거나 오도메트리를 재시작하면 초기 자세를 다시 지정합니다.

## 코드 검사

```bash
source /opt/ros/jazzy/setup.bash
export PYTHONPATH="$PWD/src/amode_manual_trial:$PWD/src/amode_driving:$PYTHONPATH"
python3 -m pytest -q src/amode_manual_trial/test src/amode_driving/test
```

위 테스트는 ROS 노드나 시뮬레이터, 모터를 시작하지 않습니다. 빌드·시험 기록과 한계는 `VALIDATION.md`에 있습니다.
센서 의존 소스는 `feature/amo-driving`의 커밋 `55a861affd6fe841edcc098fedb7651e6b7ec13f`에서 사용한 부분입니다.
