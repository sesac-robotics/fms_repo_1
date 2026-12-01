# launch

| 파일 | 내용 |
|---|---|
| `amode_bringup.launch.xml` | Pinky 구동 + LiDAR + IMU(`bno055_node`) + 바퀴 odom 공분산 + EKF. 기본 구동의 `/tf`, `/odom`은 이름을 바꾸고 EKF가 `/odom`과 odom→base_footprint TF를 냄 |
| `amode_nav.launch.py` | `pinky_navigation` Nav2를 패키지 지도·설정으로 실행. `map:=`, `params_file:=`로 바꿀 수 있음 |
