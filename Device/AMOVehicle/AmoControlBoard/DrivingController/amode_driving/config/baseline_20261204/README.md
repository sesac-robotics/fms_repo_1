# 주행 베이스라인 (2026-12-04 긴 주행 3회 성공 구성)

RPP + AMCL + EKF(IMU) + 비전 경로 보정. 상세 설명은 Confluence "실물 핑키 주행 현재 설정" 페이지.

## EKF (실제 구성)
- 회전 속도: IMU. BNO055(`bno055_node`) → `imu_bias`(자이로 바이어스 제거) → `/imu_unbiased`, imu0 index 11
- 휠 `/wheel/odom_cov`, 라이다 `/laser/odom`: vx, vy만 (index 11 false)
- 20 Hz. IMU 설정은 `amode_ekf.yaml`의 `imu0: /imu_raw`를 bringup launch가 `/imu_unbiased`로 덮어쓴다
- 확인: `ekf_node_info.txt` (실행 중 구독 목록)

## 실행 순서
1. P-1 `amode_bringup` (`drive_topic:=/cmd_vel_lk`)
2. P-2 `amode_nav map:=$HOME/maps/track_slam_v2.yaml`
3. `ros2 lifecycle get /controller_server` 가 active 이면 `runtime_params.sh` 실행 (Nav2를 다시 켜면 다시 실행)
4. `lane_keeper enabled:=false` → `lane_camera fps:=6` → `lane_paint` → 오버레이 → `lane_planner`
5. RViz 2D Pose Estimate 필수 (AMCL 시작 위치가 지도 밖)

## 파일
| 파일 | 내용 |
|---|---|
| `params/*.yaml` | 2026-12-07 실행 중 덤프 (런타임 값 적용 후) |
| `runtime_params.sh` | Nav2 active 후 적용하는 8개 값 |
| `ekf_node_info.txt` | EKF 실제 구독 목록 |
| `lane_camera_cmd.txt` | lane_camera 실행 인자 (노드가 spin 없이 돌아 덤프 불가) |
| `node_list.txt`, `code_md5.txt` | 실행 중 노드, Pinky 코드 md5 |

## 주의
- `lane_planner` 코드 기본값은 베이스라인과 다르다 (tape_map 경로, heading fix, max_shift, xte_stop). 실행 인자나 `params/lane_planner.yaml`을 쓸 것
- `params/lane_planner.yaml`은 `dry_run: false` 다. 불러오면 바로 주행한다
- 정지: lane_keeper를 먼저 끄지 말 것. Nav2 목표를 취소해 정지시킨 뒤 끈다

## 주행 전 점검 (preflight.sh)
- 터미널 올리기 전: `preflight.sh` → ❌ 이면 `preflight.sh --kill`
- 모두 올린 뒤: `preflight.sh --topics` → 중복 발행(❌)이 있으면 주행 금지
- 배경: 이전 실행이 남아 토픽이 겹쳐 들어오면 IMU 구성이 오히려 나빠 보였다. 전체 리부트 후 정상 주행

## 성공 주행 로그
- `logs/lane_paint_162557.csv`: 2026-12-04 16:25~16:58, 긴 주행 3회 성공 때 lane_paint 기록

## 한 번에 실행 (start_baseline.sh)
- `start_baseline.sh`: preflight → bringup → Nav2 active 대기 → runtime_params → 나머지 노드를 tmux 세션 `amode` 하나로 띄움 (`sudo apt install -y tmux` 필요)
- `tmux attach -t amode` 로 창 보기 (Ctrl+b n 이동, Ctrl+b d 나오기)
- `stop_baseline.sh`: 로봇이 멈춘 상태에서 실행. lane_keeper·bringup 을 마지막에 끔
- 2026-12-07 확인: 스크립트로 띄운 7개 노드의 파라미터 덤프가 12-04 기록과 동일. 실제 주행 확인은 다음 주행 때
