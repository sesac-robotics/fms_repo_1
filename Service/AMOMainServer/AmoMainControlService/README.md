# Main Control

Python으로 호출 접수, 배차, 운행 상태 전이와 권한을 관리합니다. 업무 규칙과 외부 입출력을 분리합니다.

## 연동 범위

Admin과 Web Service는 TCP, AI Interface는 HTTP, 차량·차고·신호는 ROS 2로 연결합니다. 이 서비스만 PostgreSQL에 직접 접근합니다.

## 통합 전 검증

중복 배차 방지, 권한 검사, 연결 단절, 재연결 시 이전 명령의 재실행 방지를 검증합니다.

## 구현 계획

다음 단계(DB, TCP, ROS 2, 실차, 교차로)와 완료 기준은 [docs/plan.md](docs/plan.md)에 있습니다.
VS Code에서는 "docs/plan.md의 Stage N을 구현해"처럼 단계 번호로 지시합니다.

## 현재 구현 범위

설계는 Confluence의 [Main Control Python 설계](https://k8c1.atlassian.net/wiki/spaces/K8C1sesac/pages/23527524),
업무 규칙은 [FMS 동작 명세](https://k8c1.atlassian.net/wiki/spaces/K8C1sesac/pages/22544428)를 따릅니다.
FMS 핵심(배차, 상태 머신, 보고 대조, 예외 처리), PostgreSQL 저장, FMS용 TCP 포트(로그인, 운영 현황, 운영자 명령)와
[편도 운행 시험](../../../tests/integration/README.md)에서 Kotlin 고객 요청, 임시 PostgreSQL, 로컬 ROS 2 통신과 PyQt 화면을 함께 검증했습니다. 실차 검증은 남아 있습니다.
시뮬레이션 결과는 실차 결과가 아닙니다.

| 폴더 | 내용 |
| --- | --- |
| `amo_main_control/domain/` | 상태 머신, 배차 규칙, 보고 대조, 배터리 규칙. DB·네트워크·ROS를 모릅니다 |
| `amo_main_control/application/` | 유스케이스(호출, 배차, 보고, 연결, 탑승 확인)와 포트(Protocol) |
| `amo_main_control/adapters/` | 포트 구현: PostgreSQL(`db/`), FastAPI 라우트(`http/`), FMS TCP 포트(`tcp/`), mock 차량·경로·시뮬레이터(`mock/`) |
| `amo_main_control/runtime.py` | 환경 변수에 따라 무엇을 띄울지 정한다(DB, 시뮬레이션, 계정) |

## 실행

```bash
uv sync
env -u PYTHONPATH uv run pytest
uv run ruff format --check . && uv run ruff check .
uv run amo-main-control          # http://127.0.0.1:18088/api/health
```

ROS 2를 `source`한 터미널에서는 ROS의 `PYTHONPATH` 때문에 pytest가 실패할 수 있다.
그때는 `env -u PYTHONPATH uv run pytest`로 실행한다.

DB 테스트는 Docker로 임시 PostgreSQL 컨테이너를 띄우고 끝나면 지운다. 강의실 DB에는 접속하지 않는다.
Docker가 없으면 DB 테스트는 건너뛴다.

### 세 가지 서비스 시연

저장소 루트에서 `./demo`를 실행하면 [고객 API](../../../interfaces/http/README.md)와 [관제 API](../../../interfaces/tcp/README.md)가 동일한 메모리 차량 4대와 호출을 공유합니다. 실제 장비와 교실 DB는 사용하지 않습니다.

- 택시는 승하차 확인으로 진행합니다. 렌터카는 차량 인수부터 이용 시간을 계산합니다. 다음 정류장에서 조기 반납하거나, 시간 만료 후 안전하게 정차하고 하차를 확인해야 배차를 종료합니다.
- 화물은 `CARGO_LOAD`에서 상차·결착과 주행 설정 적용을 확인합니다. 집하·배송 후 `CARGO_UNLOAD`에서 같은 카트를 분리하고 일반 주행 설정 복귀를 확인합니다. 승객 판정으로 화물을 인수할 수 없습니다.
- 일반 운행은 세 서비스 모두 PostgreSQL에 저장합니다. 시연용 자동 관측은 일반 운행에 사용하지 않습니다.

### 시뮬레이션 모드 (DB 없이)

로봇 없이 FMS 화면을 확인할 때 쓴다. mock Pinky 4대가 차고에서 출발해 스스로 이동·탑승·하차·충전하고,
`AMO_SIM_RIDE_EVERY_S`초마다 S1–S4 사이 호출이 생긴다. 모든 기록은 메모리에만 있고 프로세스를 끄면 사라진다.

- 차량은 [공유 지도](../../../maps/README.md)의 F-17 차로 그래프(`amode-map`, uv 경로 의존성)를 따라 최단 경로로 움직인다.
  속도는 0.1 m/s이고 어린이 보호구역에서는 0.06 m/s로 줄인다. 차고 앞마당처럼 차로 밖 장소는 가장 가까운 차로까지 직선으로 오간다.
- 배차 ETA도 같은 차로 경로 길이로 계산한다(`adapters/mock/trips.py`).
- 모의 신호 제어기 `SIG-SIM`이 실제 제어기와 같은 단계 이름으로 돈다(북쪽 초록 12초, 노랑 3초, 모두 빨강 2초, 서–동 초록 12초).
  북쪽 신호등은 NORTH 단계, 서·동쪽 신호등은 EAST 단계를 따른다. 차량은 자기 신호가 초록이 아니면 정지선 3 cm 앞에서 기다린다.
  운영 현황의 `signals[]`에 DB 모드와 같은 키로 나온다.
- PostgreSQL 모드에서는 시작할 때 F-17 버전과 장소를 등록합니다. 이전 지도는 보존하고, 같은 버전의 장소 좌표가 다르면 시작을 중단합니다.

```bash
AMO_SIMULATION=1 AMO_DEV_PASSWORD='<개발용 비밀번호>' uv run amo-main-control
# FMS TCP 127.0.0.1:18087 에 admin@amo.local / <개발용 비밀번호> 로 로그인
```

### 발표용 차고

저장소 루트의 `./demo`는 메모리에서만 차량별 모의 충전 칸을 사용합니다. 발표 중에는 복귀 차량을 중간에 재배차하지 않습니다. 차고 안의 지정 지점까지 주행한 뒤 입차와 충전 시작을 따로 보고합니다. 충전 종료와 칸 해제도 별도 보고합니다. 칸을 해제하고 배터리가 70% 이상이면 대기로 전환합니다. 충전이 완료된 대기 차량은 새 호출을 받을 때까지 차고에 남습니다. 일반 관제의 복귀 중 재배차 규칙은 그대로입니다.

### PostgreSQL 일반 운행

[Flyway로 V27까지 적용](../AmoDB/README.md)한 개발 DB를 사용합니다. 이 폴더에서 `AMO_DB_DSN`과 `AMO_JWT_SECRET`을 환경 변수로 준비하고 실행합니다. `AMO_SIMULATION`과 `AMO_ROS_VEHICLES`는 기본적으로 비워 둡니다.

```bash
uv run --locked amo-main-control
```

[Web Service](../../WebServer/AmoWebService/README.md)를 같은 컴퓨터에 연결합니다. 고객은 `users.id`와 연결된 기존 `PASSENGER` 계정으로 로그인합니다. 택시·렌터카·화물 모두 호출과 본인 이력을 지원합니다. 차량 연결이 없으면 호출은 `WAITING_DISPATCH`로 남고 차량 명령은 503을 반환합니다. 실제 관측 없이 이동이나 서비스 완료를 기록하지 않습니다.

새 계정이 필요한 개발 DB에서만 아래 명령을 사용합니다. 두 번째 예시의 `123`은 아직 연결된 계정이 없는 실제 고객 프로필 번호로 바꿉니다. 비밀번호는 터미널에서 입력합니다. 기존 계정은 변경하지 않습니다.

```bash
uv run --locked amo-main-control-account --email admin@example.test --name Admin --role ADMIN
uv run --locked amo-main-control-account --email rider@example.test --name Rider --role PASSENGER --profile-user-id 123
```

- 대여 시간은 인수 확인부터 계산합니다. 고객이 목적지를 지정하거나 반납을 요청하며, 시간 만료만으로는 배차가 끝나지 않습니다. 정차 후 하차 확인이 필요합니다.
- 화물은 상차·결착·주행 설정·집하·배송·분리·일반 주행 설정을 순서대로 확인합니다. [판정 경로와 입력](../../../interfaces/http/README.md)을 참조합니다.
- `AMO_SIMULATION=1`을 함께 지정하면 모의 차량 4대와 운행이 DB에 저장됩니다. 폐기할 수 있는 시험 DB에서만 사용합니다. 자동 호출을 끄려면 `AMO_SIM_RIDE_EVERY_S=0`을 지정합니다.

### 외부 차량 연결과 검증 범위

일반 서버에는 모의 차량이 생성되지 않습니다. 로컬 ROS 2 Jazzy에서만 `AMO_ROS_VEHICLES`로 차량 연결을 켤 수 있습니다. DB에 등록된 전체 차량 번호와 서로 다른 도메인을 지정합니다. 로컬 IF-04/05 노드만 사용하며 이 서비스는 모터 제어 토픽을 발행하지 않습니다. 차량 재등록 후에는 운영자 재시작 승인이 필요합니다.

저장소 루트에서 `amo_msgs` 빌드와 Main Control의 `uv sync --locked`를 마친 뒤 실행하는 예입니다. `AMO_VISION_KEY`와 `AMO_CARGO_KEY`는 실제 관측을 전송하는 장치와 각각 공유하는 별도 비밀값입니다. 해당 키가 없으면 내부 경로도 열리지 않습니다.

```bash
unset AMO_SIMULATION ROS_STATIC_PEERS ROS_DISCOVERY_SERVER PYTHONPATH
source /opt/ros/jazzy/setup.bash
source install/local_setup.bash
export ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST AMO_HTTP_HOST=127.0.0.1
export AMO_ROS_VEHICLES='TEST-01:87,TEST-02:88'
cd Service/AMOMainServer/AmoMainControlService
.venv/bin/python -c 'import sys; sys.path.append("/usr/lib/python3/dist-packages"); from amo_main_control.main import main; main()'
```

[일반 운행 시험](tests/db/test_services.py)은 폐기용 PostgreSQL과 모의 차량 보고로 실제 고객 API, 승하차·화물 판정, 중복 처리와 재시작 복구를 검증합니다. 위 ROS 환경에서 `.venv/bin/python -c 'import sys; sys.path.append("/usr/lib/python3/dist-packages"); import pytest; sys.exit(pytest.main(["-q","tests/db/ros_service_check.py"]))'`로 수신기와 메시지 변환을 점검합니다. 기존 DrivingController의 `ros/taxi.py`는 편도 전용입니다. 대여·화물 전용 명령을 처리할 차량 연동기와 실물 카트·센서 검증은 별도로 필요합니다.

| 환경 변수 | 내용 |
| --- | --- |
| `AMO_DB_DSN` | PostgreSQL 접속 문자열. 쓰기 저장소에 V27이 필요합니다. |
| `AMO_JWT_SECRET` | 토큰 서명 키(32바이트 이상). DB를 쓰면 필수. DB 없는 시뮬레이션에서 없으면 실행마다 새로 만든다 |
| `AMO_PASSENGER_TCP_PORT` | Web Service 전용 루프백 TCP 포트(기본 18086) |
| `AMO_VISION_KEY` | 차량 연결과 32자 이상의 내부 키가 있으면 승하차 판정 수신을 켜고 모의 자동 승하차를 끕니다. 로컬에서는 `AMO_HTTP_HOST=127.0.0.1`을 지정합니다. |
| `AMO_CARGO_KEY` | 내부 화물 판정용 32자 이상 ASCII 키입니다. 판정 키가 하나라도 설정되면 모의 자동 승하차와 화물 인계가 중단됩니다. |
| `AMO_ROS_VEHICLES` | 로컬 ROS 2 차량 번호와 도메인 목록입니다. 시뮬레이션과 동시에 사용할 수 없습니다. |
| `AMO_SESSION_TTL_S` | 로그인 유지 시간(기본 43200초 = 12시간) |
| `AMO_SIMULATION` | `1`이면 mock 차량 4대로 FMS를 돌린다 |
| `AMO_DEV_PASSWORD` | DB 없는 시뮬레이션의 `admin@amo.local` 비밀번호. 메모리에만 있다 |
| `AMO_SIM_RIDE_EVERY_S` | 시뮬레이션 호출 간격(기본 30초, `0`이면 자동 호출 없음) |
| `AMO_FMS_HOST`, `AMO_FMS_PORT` | FMS TCP 주소와 포트(기본 `127.0.0.1:18087`). TLS가 없으므로 LAN에 열기 전에 정한다 |
| `AMO_HTTP_HOST`, `AMO_HTTP_PORT` | HTTP 주소와 포트(기본 `0.0.0.0:18088`). 기본은 상태 확인만 |

비밀값(DSN, JWT 키, 비밀번호)은 로그와 설정 출력에 나오지 않는다. 저장소에도 넣지 않는다.
TCP 프레임, 경로, 오류 코드는 [TCP 계약](../../../interfaces/tcp/README.md)에 있다.

## DB 저장 규칙

- 업무 코드는 메모리의 기록을 다루고, 트랜잭션이 끝날 때 바뀐 것만 DB에 쓴다. 실패하면 DB와 메모리를 모두 되돌리고 그 명령은 보내지 않는다.
- 같은 DB에는 Main Control 하나만 쓸 수 있다(advisory lock). 두 번째 프로세스는 `StoreInUse`로 거부한다.
- 차량 상태는 `state_scope = 'VEHICLE'`인 마지막 사건, 운영자 승인 대기·정지·연결은 `state_scope = 'FMS'`인 마지막 사건이다.
  그래서 비상 정지 보류는 재시작해도 풀리지 않는다.
- 재시작 전에 보내지 못한 명령은 다시 보내지 않는다. 응답 없음(5초)으로 처리해 운영자 승인을 기다린다.

## 차량을 움직이는 규칙

- `MOVE_TO`는 `application/motion.py`의 `resume()`만 보낸다. 연결돼 있고, 재시작 승인 대기가 아니고,
  정지 상태가 아닐 때만 보낸다. 못 보낸 이동은 `RESUMED`, 재시작 승인, 연결 복구 때 다시 계산해 보낸다.
- 비상 정지(`EMERGENCY_STOP`)는 정지 사유가 비어 있어도 정지로 처리하고, 운영자 재시작 승인을 받아야 다시 움직인다.
- 이동을 거부·실패했거나, 명령을 보내지 못했거나, 5초 안에 응답이 없는 차량은 `NEEDS_OPERATOR` 사건을 남기고
  운영자 승인 전까지 움직이지도 배차되지도 않는다. 탑승 전 호출은 대기열로 돌아가고, 승인하면 현재 이동을 다시 보낸다.
- 새 `MOVE_TO`는 그 차량의 이전 `MOVE_TO`를 대체(`EXPIRED`/`SUPERSEDED`)한다. 이미 보냈는지는 가장 최근 `MOVE_TO`로만 판단한다.
- 연결이 10초 끊기면 `LINK_LOST`와 재시작 승인 대기가 된다. 승차지로 가던 호출은 다른 차량으로 넘기고, 원래 차량은 승인 뒤 차고로 보낸다.
  승차지에서 기다리던 차량은 호출을 유지한다.
- 재등록 때 차량이 알려 준 상태를 따른다(재부팅한 Pinky는 `CHARGING`). 상태가 5초 넘게 어긋나면 배차에서 빼고 운영자 승인을 기다린다.
- 재시작 승인 때 정리한다: 상태가 5초 넘게 어긋났던 차량은 차량이 보고한 상태를 따르고(`STATE_ADOPTED`),
  재부팅해 승차지로 갈 수 없는 차량의 탑승 전 호출은 대기열로 돌린다. 승객이 탄 채 재부팅한 차량은 승인 뒤
  목적지로 계속 간다(제안 전이 `CHARGING→TO_DEST`, `IDLE→TO_DEST`, 상태 명세 반영 필요).
- 차량 사건의 중복 검사는 epoch별이다(재부팅 뒤 같은 `event_key`가 와도 버리지 않는다).
- 명령은 커밋 순서대로 나간다(전송 잠금).
- `seq`는 보고 종류(event, result, status)마다 따로 센다. ROS 2는 토픽 사이의 순서를 보장하지 않기 때문이다.

## 운영자 명령

- `stop`은 연결된 차량이면 언제든 받는다. `resume`은 정지만 푼다. 재연결, 비상 정지, 연결 끊김, 이동 실패 뒤에는
  `restart-approval`로 승인해야 하고, 승인은 차량이 연결돼 있을 때만 받는다(끊긴 동안 미리 승인할 수 없다).
- `recall`은 배차를 끄고 차고로 보낸다. 탑승 전 호출은 다른 차량에 다시 배차되고, 승객이 타고 있으면 거부한다.
- 지금 할 수 없는 명령은 큐에 쌓지 않고 409로 거부한다. 운영자가 "아무 일도 일어나지 않았다"는 것을 알아야 하기 때문이다.
- 모든 명령은 계정 id와 함께 사건으로 남는다.

차량 모션은 기본으로 꺼져 있다. 기본 시뮬레이션은 mock 차량을 쓰고, 별도 통합 시험은 로컬 ROS 2와 주행 시뮬레이터를 쓴다.
