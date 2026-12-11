# 교차로 회전 주행 (entry-r6b)

Pinky Pro 교차로 좌·우회전 시나리오(`V2L`, `V2R`) 코드다. 팀 `basic_drive`는 수정하지 않고, PC 주행 컨테이너가 시작할 때 `turns_patch/sitecustomize.py`가 `amode_drive` 모듈 일부(`Junction`, `edgeline.centre_guess`, `LaneKeeper._cross`)를 실행 중에만 바꿔 끼운다.

- 좌회전: 안쪽 유도 점선을 순서대로 추적해 차로 중심 경로를 만들고, 점선이 시야 밖으로 나가면 측정한 곡률로 예측 주행, 출구 차선이 보이면 즉시 차선 유지로 인계. 회전 속도 0.07 m/s(예측 구간 0.85배).
- 우회전: 유도 점선 원호 추정(entry-r1), 점선이 안 보이는 구간은 측정 경로를 오도메트리로 추종.
- 회전 후 출구 차로의 다음 정지선에서 정지.
- 실차 검증(2026-12-11, 테스트 보드): 좌회전(안쪽 점선만) 2회, 우회전 1회 성공.

자세한 설명과 검증 영상: Confluence 「교차로 회전 주행 최종 (entry-r6b) — 기술 정리와 검증 영상」, 시행착오: 「교차로 회전 주행 — 시도와 시행착오 기록」.

## 파일

| 경로 | 내용 |
|---|---|
| `turns_patch/amode_live_turns.py` | 교차로 주행 본체 (entry-r6b, SHA-256 앞 12자리 `77bcdc360d03`) |
| `turns_patch/entry_r2_*.py`, `entry_r3_*.py`, `entry_r4_*.py` | 안쪽 점선 추적, 경로·출구 판정, 정지 유지 등 보조 모듈 |
| `turns_patch/sitecustomize.py` | 컨테이너 시작 시 팀 모듈에 교차로 기능을 연결 |
| `scripts/run_junction_pc.sh` | PC 주행 컨테이너 실행 (팀 이미지 `amode-lane-v4:jazzy-cpu`, `basic_drive`와 `turns_patch`를 읽기 전용 마운트) |
| `scripts/goal_stop.py` | RViz 2D Goal Pose → 좌/우회전/차선 유지 미션 전송, 목표 정지, Pinky 카메라 화면 녹화 |

## 실행 (PC, ROS_DOMAIN_ID=30)

```bash
# PC 주행기
bash Equipment/AMOVehicle/AmoControlBoard/DrivingController/junction_turns/scripts/run_junction_pc.sh

# 목표 수신기 (PC 호스트)
export FASTDDS_BUILTIN_TRANSPORTS=UDPv4
python3 Equipment/AMOVehicle/AmoControlBoard/DrivingController/junction_turns/scripts/goal_stop.py --video-topic /pinky_1/amode/stop_line_debug
```

1. RViz `2D Pose Estimate`로 시작 위치를 맞춘다.
2. `ros2 topic pub --once /amode/arm std_msgs/msg/Bool '{data: true}'`
3. 2초 안에 출구 차로에 `2D Goal Pose`를 한 번 찍는다.
4. 비상 정지: `ros2 topic pub --once /amode/arm std_msgs/msg/Bool '{data: false}'`

환경 변수: `AMODE_R6_TURN_SPEED`(좌회전 속도, 0.03~0.10, 기본 0.07), `AMODE_R6_PREDICT_SHARE`(예측 구간 배율, 기본 0.85). 카메라 보정 파일은 `run_junction_pc.sh`의 첫 번째 인자다(기본 `~/calib/pinky_de7b.yaml`).

## 한계

- 반 차로 폭은 고정값 8.75 cm(`AMODE_GUIDE_HALF_W`). 실시간 측정값은 로그에만 기록한다.
- 실제 맵 우회전(안쪽 실선 + 바깥 점선), 교차로 직진, 신호등 연동은 미검증.
