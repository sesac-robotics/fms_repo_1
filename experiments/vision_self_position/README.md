# Vision Self Position

MuJoCo에서 Pinky Pro가 북쪽 직선 구간을 출발해 네 코너를 시계 방향으로 통과한 뒤 시작점 근처에서 정지했다. 왼쪽 지도에서 주행 궤적을, 오른쪽 카메라 화면에서 도색 매칭과 위치 추정 상태를 볼 수 있다.

[외곽 한 바퀴 영상 (83초)](results/mujoco_global_map_visual_click.mp4) · [정차 화면](results/arrived_preview.jpg) · [시험 결과](results/summary.json) · [프레임별 기록](results/observations.jsonl)

| 측정 항목 | 외곽 한 바퀴 |
| --- | ---: |
| 주행 거리 | 7.97 m |
| 정차 위치와 출발 위치 사이 거리 | 0.77 cm |
| 위치 오차 P95 | 1.35 cm |
| 위치 오차 3 cm 이하 및 방향 오차 5° 이하 | 997 / 999 프레임 (99.80%) |
| 차량 영역의 도로 이탈 | 0 / 999 프레임 |

차량은 시작점에서 사전에 구축한 지도와 카메라 특징점을 대조해 초기 위치를 찾았다. 주행 중에는 카메라로 본 도색과 휠 오도메트리로 위치를 갱신했다. 시작 시 두 프레임은 위치가 확정될 때까지 정지했다. MuJoCo의 차량 위치는 화면 표시와 오차 평가에만 사용했다.

## Docker에서 위치 추정 재현

다음 명령은 저장된 MuJoCo 카메라 영상과 바퀴 센서 기록을 재생한다. `--mode tracking` 또는 `--mode cold_start`를 지정해 각각 실행할 수 있다.

```sh
cd experiments/vision_self_position
docker build -t amode-vision-self-position .
mkdir -p replay-results
docker run --rm --network none --user "$(id -u):$(id -g)" \
  -v "$PWD/replay-results:/results" amode-vision-self-position
```

`fixtures`에는 원본 카메라 영상, 동기화된 휠 오도메트리, 기준 지도와 평가용 위치가 들어 있다. Docker 벤치마크는 외곽 한 바퀴 영상과 별도로 기록된 MuJoCo 데이터로 수행했다. 주행 추정은 [1,261개 프레임](results/tracking_summary.json) 중 1,259개(99.84%)에서 기준을 충족했다. 초기 위치와 바퀴 정보 없이 시작한 [정지 상태 시험](results/cold_start_summary.json)은 74곳 중 22곳(29.73%)에서 기준을 충족했다. 정지 상태 시험에서는 저장된 출발 위치별 사진 한 장을 세 번 입력했다.

`source/localization_runtime.zip`에는 Docker 재생에 사용한 위치 추정 소스가 있다. `source/mujoco_lap_patch_sources.zip`에는 기존 AMoDE Vision 시뮬레이터에서 외곽 한 바퀴를 실행한 경로 계획 및 ROS 2 실행 소스가 있다. 외곽 주행을 다시 실행하려면 기존 워크스페이스의 MuJoCo 장면, ROS 2 Jazzy 및 등록된 지도 아틀라스가 필요하다. 명령 예시는 [재현 기록](VALIDATION.md)에 있다.
