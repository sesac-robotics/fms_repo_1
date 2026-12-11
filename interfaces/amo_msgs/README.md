# 차량 통신 계약 초안 · IF-04 / IF-05

이 패키지는 관제와 주행 양쪽에서 같은 형식으로 메시지를 생성하고 시험하기 위한 ROS 2 Jazzy 계약입니다.
[인터페이스 명세](https://k8c1.atlassian.net/wiki/spaces/K8C1sesac/pages/8028663)의 역할과
[검토 중인 v2](https://k8c1.atlassian.net/wiki/spaces/K8C1sesac/pages/22511664)의 필드를 따릅니다.
현재 범위는 편도 택시 모의 시험입니다. 실차 운행 승인을 뜻하지 않습니다.

## 연결 순서와 토픽

1. 차량은 `/amo/register`에 등록한 차량 번호와 현재 상태를 보냅니다. [RegisterVehicle](srv/RegisterVehicle.srv)은 차량 ID와 새 연결 세대(`epoch`)를 반환합니다. 거부되면 ID는 0이고 연결 세대는 빈 문자열입니다.
2. 차량별 경로는 `/amo/vehicle_{vehicle_id}/`입니다. 각 토픽은 volatile이며 아래 깊이만큼 최근 메시지를 유지합니다.
3. 재연결하면 이전 세대의 미완료 명령은 만료됩니다. 운영자가 재출발을 승인하기 전까지 이동을 보류합니다.

| 토픽 | 방향 | 메시지 | 신뢰성 · 깊이 |
| --- | --- | --- | --- |
| `cmd` | 관제 → 차량 | [VehicleCommand](msg/VehicleCommand.msg) | Reliable · 10 |
| `cmd_result` | 차량 → 관제 | [CommandResult](msg/CommandResult.msg) | Reliable · 10 |
| `event` | 차량 → 관제 | [VehicleEvent](msg/VehicleEvent.msg) | Reliable · 50 |
| `status` | 차량 → 관제 | [VehicleStatus](msg/VehicleStatus.msg) | Best Effort · 1 |

## 처리 규칙

- 차량 ID와 명령 ID는 양수입니다. 배정이 없는 차고 복귀나 운영자 명령은 배정 ID가 0입니다. 각 보고 토픽의 순번은 연결 세대별로 1부터 독립적으로 증가합니다. PostgreSQL 저장 범위에 맞춰 최댓값은 2⁶³−1입니다.
- 시간은 UTC 유닉스 시각의 초와 나노초입니다. 발신 시각과 수신 시각을 구분합니다. 발신 시각이 없거나 미래이거나 호출자가 지정한 허용 지연을 초과하면 변환을 거부합니다. 차량은 유효 시간이 지난 명령과 이전 세대 명령을 실행하면 안 됩니다.
- 출발·도착은 현재 차량과 배정, 최신 이동 명령 및 운행 상태가 일치해야 합니다. 도착 장소는 목표 장소와 같아야 합니다. 정지·비상 정지는 배정이 바뀌어도 독립적으로 처리합니다.
- 명령 완료와 실제 도착 보고는 순서가 바뀔 수 있습니다. 완료 응답만으로 탑승 대기에 들어가지 않습니다. 유효한 도착에 대해 대기 명령은 한 번만 보냅니다. 완료·거절·실패·만료된 명령의 결과를 덮어쓰지 않습니다.
- [공유 지도](../../maps/README.md)의 왼쪽 아래가 원점이며 위치는 m, 방향은 +x축에서 반시계 방향 rad, 속도는 m/s입니다. 시험은 F-17 0.3.0을 씁니다. 지도 버전은 통신 전 양쪽에서 따로 확인해야 합니다.
- 배터리 입력은 0~100%입니다. 관제는 기존 보정 곡선을 역으로 적용해 필터 입력 전압을 추정합니다. 실측 전압과 구분합니다.
- 현재 변환 범위는 이동·대기·정지·재개입니다. 경로 변경, 교차로, 화물 기능은 미연동입니다. 경로 변경을 적용하지 않은 응답의 `applied_revision_no`는 −1입니다.

## 검증과 남은 작업

[실행 절차](../../docs/checks.md#vehicle-contract-tests)로 메시지 직렬화와 로컬 노드 간 통신을 확인합니다.
[관제 변환기](../../Service/AMOMainServer/AmoMainControlService/amo_main_control/adapters/ros/vehicle_wire.py)는 노드를 시작하지 않습니다.
기존 주행 노드의 `/amode/mission` 및 `/amode/drive_status` JSON과 직접 호환되지 않습니다.
실차 연결 전에는 주행 측 에이전트, 지도 버전, 시계 동기화, 연결 단절 시 정지, 중복 명령 처리와 도메인별 통신을 별도로 검증해야 합니다.

## 주행 어댑터

[차량 변환기](../../Equipment/AMOVehicle/AmoControlBoard/DrivingController/basic_drive/amode_drive/ros/taxi.py)는 이동 명령을 현재 장소와 목표 장소의 차로 ID 및 차로상 거리(m)로 바꿉니다. 지도 ID·버전과 명령별 임무 이름을 유지합니다. 모의 시험에서는 이동과 대기만 실행합니다. 출발 후 새 위치가 목표 진입점에서 5 cm 이내이고 측정 속도가 0.002 m/s 이하일 때 도착을 인정합니다. 시각은 1초 이내이며 순서가 증가해야 합니다. 이 값들은 모의 시험 기준입니다.

## 차고 · IF-10

- `/amo/depot/reserve`에서 [SlotReserve](msg/SlotReserve.msg)를 보냅니다. 같은 차량이나 칸에 진행 중인 배정은 하나입니다.
- `/amo/depot/slot_event`의 [SlotEvent](msg/SlotEvent.msg)로 점유, 충전 시작·종료·오류와 출차를 구분합니다. 할당 후 발생하고 수신 시점에서 5초 이내인 최신 관측만 받습니다. 두 토픽은 Reliable이며 깊이는 각각 10, 50입니다.
- 충전 종료만으로 칸을 비우지 않습니다. 충전 상태에서 대기로 전환하려면 배터리가 70% 이상이며 시설 배정이 해제돼야 합니다. 새 배차 때 경로 소모량과 통신 상태를 따로 확인합니다.

## 신호 장치 · IF-11

`/traffic_light_N/cmd`는 Reliable 깊이 10, `/traffic_light_N/state`는 Best Effort 깊이 5의 `std_msgs/String`입니다. 장치 번호 N은 1~4입니다. 명령은 `AUTO`, `HOLD`, `PLAN`이며 시간 단위는 ms입니다. [허용 범위](../../Service/AMOMainServer/AmoMainControlService/amo_main_control/domain/signals.py)를 확인합니다.

2초 간격으로 처음 전송을 포함해 최대 5회 시도합니다. 10초 내 응답이 없으면 시간 초과를 기록합니다. 장치가 보낸 명령 응답과 실제 보고된 현시는 별개입니다. 순번과 가동 시간이 되돌아가면 장치 재시작 여부를 확인해야 합니다. [모의 시연](../../tests/integration/README.md)은 별도 네임스페이스에서 시험합니다.
