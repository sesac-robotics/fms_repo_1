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
지금은 FMS 핵심(배차, 상태 머신, 보고 대조, 예외 처리)과 PostgreSQL 저장을 mock 차량과 임시 DB로만 검증했습니다.
TCP, ROS 2 연결과 실차 검증은 아직 없습니다. 실행한 서버는 상태 확인과 운영 현황 조회만 제공하고 배차는 하지 않습니다.

| 폴더 | 내용 |
| --- | --- |
| `amo_main_control/domain/` | 상태 머신, 배차 규칙, 보고 대조, 배터리 규칙. DB·네트워크·ROS를 모릅니다 |
| `amo_main_control/application/` | 유스케이스(호출, 배차, 보고, 연결, 탑승 확인)와 포트(Protocol) |
| `amo_main_control/adapters/` | 포트 구현: PostgreSQL(`db/`), HTTP(FastAPI, 상태 확인과 운영 현황), mock 차량과 경로 |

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

| 환경 변수 | 내용 |
| --- | --- |
| `AMO_DB_DSN` | PostgreSQL 접속 문자열. 없으면 운영 현황은 503 |
| `AMO_DEV_TOKEN` | `GET /api/operations`의 개발용 Bearer 토큰. 없으면 503. Stage 5에서 로그인으로 교체 |
| `AMO_HTTP_HOST`, `AMO_HTTP_PORT` | HTTP 주소와 포트(기본 `0.0.0.0:18088`) |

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
- 차량 사건의 중복 검사는 epoch별이다(재부팅 뒤 같은 `event_key`가 와도 버리지 않는다).
- 명령은 커밋 순서대로 나간다(전송 잠금).
- `seq`는 보고 종류(event, result, status)마다 따로 센다. ROS 2는 토픽 사이의 순서를 보장하지 않기 때문이다.

차량 모션은 기본으로 꺼져 있다. 지금 단계는 mock 차량으로만 동작한다.
