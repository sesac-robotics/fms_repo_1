# amode_driving

AMoDE Pinky Pro 주행 패키지입니다. IMU 안전 드라이버, EKF(바퀴 + IMU), Nav2(AMCL + RPP) 설정,
차선 그래프 경로 생성기(`lane_planner`)를 담고 있습니다.

> 현재 결과는 **시험 맵**에서 Pinky 1대로 얻은 것입니다. 최종 트랙 지도와 4대 동시 주행은 아직 검증하지 않았습니다.

## 구성

| 실행 이름 | 역할 |
|---|---|
| `bno055_node` | BNO055 IMU. 소프트웨어 리셋 없이 설정하고, 자이로를 rad/s로 `imu_raw`에 발행. 값이 멈추면 발행 중단 후 재설정 |
| `wheel_odom_cov` | `/wheel/odom`에 공분산을 붙여 `/wheel/odom_cov`로 재발행 (기본 구동은 공분산이 0) |

## 설치 (Pinky)

```bash
sudo apt install python3-smbus2 ros-jazzy-robot-localization
mkdir -p ~/amode_ws/src && cd ~/amode_ws/src
git clone --filter=blob:none --sparse https://github.com/sesac-robotics/fms_repo_1.git
cd fms_repo_1 && git sparse-checkout set Device/AMOVehicle/AmoControlBoard/DrivingController
cd ~/amode_ws && colcon build --symlink-install
```

## 시험

```bash
python3 -m pytest -q test
```

ROS와 하드웨어 없이 그래프 계산과 IMU 데이터 해석을 시험합니다.
