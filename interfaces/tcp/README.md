# TCP 계약

Admin 및 Web Service와 Main Control 사이의 요청과 응답 형식을 관리합니다.

## 연동 범위

메시지 경계, 최대 크기, 인증, 요청 식별자, 시간 제한과 오류 규칙을 양쪽이 합의합니다.

## 통합 전 검증

분할 수신, 연속 메시지, 중복 요청, 연결 종료 및 권한 거부를 시험합니다.

## 프레임 (v1)

이전 PyQt FMS(`f73221a`의 `amo_fms/control_tcp.py`)가 쓰던 프레임을 그대로 쓴다.

| 항목 | 규칙 |
| --- | --- |
| 경계 | 4바이트 big-endian 길이 + 그 길이만큼의 UTF-8 JSON |
| 최대 크기 | 길이 1 MiB(1,048,576바이트). 0이면 400, 넘으면 본문을 읽지 않고 413 |
| 연결 | 연결 하나에 요청 하나. 응답 프레임 하나를 보내고 서버가 연결을 닫는다. 뒤에 붙은 바이트는 무시한다 |
| 시간 제한 | 연결부터 응답까지 10초. 넘으면 응답 없이 닫는다 |
| 보안 | TLS 없음. 그래서 기본은 `127.0.0.1`에서만 연다. LAN에 열기 전에 TLS 또는 VPN을 정한다 |

요청 봉투:

```json
{"method": "POST", "path": "/api/auth/login",
 "headers": {"Accept": ["application/json"], "Content-Type": ["application/json"]},
 "body": "<JSON 본문의 Base64, 없으면 빈 문자열>"}
```

- `method`: `GET`, `POST`, `PUT`, `DELETE`.
- `path`: `/`로 시작하고 공백이 없다. `?` 뒤는 query string이다.
- `headers`: 값은 문자열 목록(문자열 하나도 받는다). 인증은 `Authorization: ["Bearer <token>"]`.

응답 봉투:

```json
{"status": 200, "headers": {"Content-Type": ["application/json"]}, "body": "<Base64>"}
```

오류 본문은 항상 `{"detail": "<CODE>"}`이다.

## FMS 포트 18087

이 포트는 아래 표와 직원 전용 신호 명령 경로만 받는다. 서버에 있어도 목록에 없는 경로는 404다(`/api/health`는 이 포트에서 제외).

| 요청 | 본문 | 성공 응답 |
| --- | --- | --- |
| `POST /api/auth/login` | `{"email", "password"}` | 200 `{"token", "expiresAt", "account": {"id", "name", "role"}}` |
| `POST /api/auth/logout` | 없음 | 204 |
| `GET /api/operations` | 없음 | 200 운영 현황(아래) |
| `POST /api/vehicles/{id}/stop` | 없음 | 202 `{"commandId"}` |
| `POST /api/vehicles/{id}/resume` | 없음 | 202 `{"commandId"}` |
| `POST /api/vehicles/{id}/restart-approval` | 없음 | 202 `{"approved": true}` |
| `POST /api/vehicles/{id}/recall` | 없음 | 202 `{"recalled": true}` |
| `PUT /api/vehicles/{id}/dispatch-enabled` | `{"enabled": bool}` | 200 `{"dispatchEnabled"}` |

차량 명령과 현황 조회에는 유효한 직원 토큰이 필요하다. 202는 "차량에 명령을 보냈다"는 뜻이지 "차량이 실행했다"는 뜻이 아니다.
실행 결과는 운영 현황의 상태와 사건으로 확인한다.

### 로그인과 세션

- `ADMIN`, `OPERATOR` 역할이고 `ACTIVE`인 `amo_accounts`만 로그인할 수 있다. 비밀번호는 bcrypt다.
- 토큰은 JWT HS256(`iss=amo-main-control`, `aud=amo-staff`, `sub`=계정 id, `jti`=`amo_sessions.id`)이다.
- 요청마다 서명뿐 아니라 세션 행(만료, 취소)과 계정 상태를 확인한다. 로그아웃하거나 계정을 정지하면 그 토큰은 바로 401이 된다.
- 로그인 실패 이유(없는 계정, 틀린 비밀번호, 승객 계정, 미승인)는 모두 같은 401 `UNAUTHORIZED`로 답한다.

### 운영자 명령 규칙

| 명령 | 받는 경우 | 거부(409 `detail`) |
| --- | --- | --- |
| `stop` | 연결된 차량, 어떤 상태든(승인 대기 중에도) | `VEHICLE_NOT_CONNECTED` |
| `resume` | 운영자 정지 등으로 멈춘 차량 | `RESTART_APPROVAL_REQUIRED`(승인 대기면 승인으로), `NOT_STOPPED` |
| `restart-approval` | 연결돼 있고 승인 대기인 차량. 멈춰 있으면 RESUME도 보낸다 | `VEHICLE_NOT_CONNECTED`, `NOTHING_TO_APPROVE` |
| `recall` | 배차를 끄고 차고로 보낸다. 탑승 전 호출은 대기열로 돌아간다 | `PASSENGER_ON_BOARD`, 화물 배차 중인 경우 `CARGO_RECOVERY_REQUIRED` |
| `dispatch-enabled` | 배차 대상에 넣거나 뺀다 | 없음 |

없는 차량은 404 `NOT_FOUND`, 차량 연결(mock 또는 ROS 2)이 없는 서버는 503 `VEHICLE_LINK_NOT_READY`다.
모든 명령은 `OPERATOR_COMMAND`(승인은 `RESTART_APPROVED`) 사건에 계정 id와 함께 남는다.

### 운영 현황

`GET /api/operations`의 키는 이전 PyQt 파서가 읽던 것과 같다.

| 키 | 항목 |
| --- | --- |
| `vehicles[]` | `id`, `vehicleNo`, `status`, `stateSince`, `reportedState`, `batteryPercent`, `batteryVoltageV`, `batteryLevel`, `connection`, `stopReason`, `xM`, `yM`, `yawRad`, `speedMps`, `positionAt`, `dispatchEnabled`, `needsOperator`, `lastReportAt`, `unavailableReason`, `bay` |
| `requests[]` | `id`, `pickup`, `destination`, `status`, `passengerName`, `vehicleNo`, `serviceType`, `servicePhase`, `rentalDurationS`, `rentalRemainingS`, `receivedAt`, `dispatchId`, `assignedAt`, `pickupEtaS`, `arrivalEtaS`, `arrivalTarget`, `arrivalReportedAt` (최근 50건과 현재 배차된 호출) |
| `events[]` | `id`, `time`(UTC, `Z`), `type`, `vehicle`, `detail`, `requestId` (최근 50건) |
| `commands[]` | `id`, `vehicle`, `type`, `target`, `status`, `outcome`, `issuedAt`, `settledAt` (최근 20건) |
| `signals[]` | `receivedAt`, `state{...}` |

- `passengerName`은 연결된 고객 계정 또는 프로필의 이름입니다. 확인할 수 없으면 `null`입니다. `vehicleNo`는 현재 배차가 있을 때만 표시합니다.
- `serviceType`은 호출의 유형입니다. `ONE_WAY`는 편도 택시, `RENT`는 시간제 대여, `CARGO`는 화물입니다. `rentalDurationS`는 대여 시간(초)입니다. 세 유형의 `servicePhase`와 남은 대여 시간 `rentalRemainingS`는 [고객 API](../http/README.md)와 같습니다. 인수 전 대여 목적지는 `null`입니다. V27부터 PostgreSQL에서 대여 기한과 남은 시간, 반납 요청과 화물 확인 단계를 복구합니다.
- `receivedAt`은 서버 접수 시각입니다. 배차가 끝나면 `dispatchId`, `assignedAt`(배차 시각), `pickupEtaS`는 `null`입니다. `pickupEtaS`는 배차 당시의 예상 승차지 이동 시간(초)입니다.
- 실시간 `requests[]`의 `arrivalEtaS`와 `arrivalTarget`은 [고객 API](../http/README.md)의 현재 배차·이동 명령·위치 보고를 그대로 사용합니다. `PICKUP`은 승차·인수·집하 지점, `DESTINATION`은 목적지 또는 배송 지점입니다. 배차 시점의 `pickupEtaS`로 대체하지 않습니다.
- `arrivalReportedAt`은 같은 차량의 `positionAt` 및 고객 앱의 `vehiclePosition.reportedAt`과 동일한 UTC 시각입니다. `arrivalEtaS`는 이 시점부터 남은 실제 주행 초를 올림한 값입니다. 2배속 시연도 이미 환산된 값이므로 화면에서는 경과한 실제 초만 뺍니다. 신호 대기와 향후 정차 시간은 포함하지 않습니다.
- 배차·차량·상태·위치 시각이 일치하지 않거나 위치 보고 후 3초 초과, 연결 단절, 정지·승인 대기, 인계·차고 이동·종료 상태이면 세 필드는 모두 `null`입니다. 일반 PostgreSQL 운행에서도 연결된 차량의 새 보고만 사용합니다. DB 이력만으로 실시간 값을 복원하지 않습니다.
- `events[].requestId`는 사건에 기록된 호출, 배차 또는 명령에서 확인합니다. 근거가 없으면 `null`입니다. 과거 사건을 현재 차량의 다른 승객과 연결하지 않습니다.
- `signals[]`: 신호 제어기마다 한 건. `state`는 `signalId`, `seq`, `phase`(`NORTH_GREEN`, `NORTH_YELLOW`, `ALL_RED`, `EAST_GREEN`, `EAST_YELLOW`),
  `mode`, `holdTarget`, `remainingMs`, `uptimeMs`, `plan{...}`, `planPending`, `lastCommand`, `commandResult`. DB 모드는 `signal_latest`, 시뮬레이션은 모의 제어기 `SIG-SIM`에서 온다.
- 모든 시각은 UTC입니다. `status`는 관제 상태, `stateSince`는 그 상태가 시작된 시각입니다. `reportedState`는 차량이 마지막 상태 보고에서 보낸 값입니다. `lastReportAt`은 마지막 보고 수신 시각, `positionAt`은 위치를 담은 상태 보고 수신 시각입니다. 명령 응답만으로 위치가 갱신되지는 않습니다.
- `batteryVoltageV`는 필터를 거친 전압(V), `batteryLevel`은 `OK`, `LOW`, `CRITICAL`, `UNKNOWN`입니다. PostgreSQL에는 잔량(%)만 저장하므로 두 값은 `null`입니다.
- `bay`에는 사용 중인 칸의 `place`, `purpose`(`PARK` 또는 `CHARGE`), `status`, `allocatedAt`, `enteredAt`이 있습니다. 예약(`RESERVED`), 점유(`OCCUPIED`), 충전(`CHARGING`), 충전 종료(`ENDED`), 오류(`FAULT`)를 구분합니다. 입차 확인 전에는 `enteredAt`이 `null`입니다. 미배정 또는 이탈 확인 후에는 `bay`가 `null`입니다.
- `unavailableReason`: 지금 새 호출을 받을 수 없는 이유. `DISPATCH_DISABLED`, `NOT_CONNECTED`, `PAUSED`(정지 또는 승인 대기),
  `STATE_<상태>`, `BATTERY_UNKNOWN`, `BATTERY_LOW`, `NOT_REGISTERED`. 받을 수 있거나 운행 중이면 `null`.
- `commands[].status`: `ISSUED`(보냈고 답 없음), `ACCEPTED`, `COMPLETED`, `REJECTED`, `FAILED`(`outcome`에 `NO_ACK`,
  `SEND_FAILED` 등), `EXPIRED`(재연결 또는 새 이동 명령으로 대체). 202 응답의 `commandId`로 찾는다.

## 상태 코드

| 코드 | 뜻 |
| --- | --- |
| 400 | 프레임·봉투·본문 오류 (`EMPTY_FRAME`, `INVALID_JSON`, `INVALID_ENVELOPE`, `INVALID_PATH`, `INVALID_HEADERS`, `INVALID_BODY`) |
| 401 | 토큰 없음, 틀림, 만료, 로그아웃, 계정 정지 (`UNAUTHORIZED`) |
| 404 | 이 포트에 없는 경로, 없는 차량 (`NOT_FOUND`) |
| 409 | 지금 차량에 맞지 않는 명령 (위 표의 코드) |
| 413 | 1 MiB 초과 (`FRAME_TOO_LARGE`) |
| 422 | JSON 본문의 필드 오류 |
| 503 | DB 연결 불가(`DATABASE_UNAVAILABLE`), 현황 원본 없음, 차량 연결 없음 |

구현과 시험: [Main Control](../../Service/AMOMainServer/AmoMainControlService/README.md)의
`adapters/tcp/`와 `tests/tcp/`.

## 고객 전용 IF-02 · 18086

[고객 HTTP 경로](../http/README.md)만 위의 길이·JSON 규격으로 전달합니다. 한 연결에서 요청 한 건과 해당 응답 한 건을 교환하고 종료합니다. Web Service가 고객 토큰과 콘텐츠 유형을 전달하고 Main Control이 역할과 세션을 확인합니다. 고객과 직원은 서명 대상과 허용 역할이 달라 토큰을 서로 쓸 수 없습니다.

## 직원 전용 신호 명령 · 18087

`POST /api/signals/SIG-01/commands`의 본문 예는 `{"command":"HOLD ALL_RED"}`입니다. SIG-01~04 중 등록된 장치만 대상으로 합니다. ADMIN 또는 OPERATOR가 접수하면 202와 `commandId`를 돌려줍니다. 미연결은 503, 전송 중이거나 구독자가 없으면 409, 잘못된 명령은 422입니다. 실제 응답과 표시 상태는 [IF-11](../amo_msgs/README.md)에서 확인합니다.

### Admin Web의 IF-03 확장

브라우저는 별도 로컬 HTTP 게이트웨이를 사용합니다. 아래 경로는 차량·신호 명령을 전달하지 않습니다.
브라우저의 `GET /api/operations`는 TCP의 `GET /api/browser/operations`로 변환합니다.
기존 FMS 현황에 `demo`, `tests`, `vision`을 추가합니다. 기본 FMS 응답은 그대로 유지합니다.

| 경로 (`/api` 이후) | 역할과 동작 |
| --- | --- |
| `POST /auth/register/admin` | 이름, 이메일, 비밀번호(8자 이상, UTF-8 72바이트 이하)로 승인 대기 신청 |
| `GET /auth/me`, `GET /menu` | 현재 직원과 메뉴 설정 조회 |
| `GET /admin/members/page` | 관리자만 회원 검색 및 페이지 조회 |
| `PUT /admin/members/{id}/approval` | 관리자만 타 직원의 승인·역할 변경·정지. 기존 세션 철회와 감사를 함께 저장 |
| `PUT /admin/members/{id}/google-operator` | 관리자가 연결된 고객에게 별도 운영 계정 발급 |
| `GET /admin/menu`, `PUT /admin/menu/{key}` | 관리자만 표시 순서·다국어 이름·공개 설정 변경 |
| `GET /operations/{kind}` | 직원의 호출·운행·이벤트·명령·시험 이력. 감사 이력은 관리자 전용 |
| `GET /operations/requests/{id}/route` | 배차와 송신 세대별 경로(최대 2,000점), 이벤트(최대 100개), 잘림 여부 |

이력 종류는 `requests`, `trip-history`, `events`, `commands`, `test-history`, `audit`입니다.
`q`, `offset`, `limit`(1~100), `from`(포함), `until`(제외), 호출의 `serviceType`으로 검색합니다.
시각에는 시간대를 포함합니다. 응답은 `rows`와 전체 일치 건수 `matching`입니다.

Google 설정은 `GET /auth/google/config`에서 확인합니다. `POST /auth/google`, `POST /auth/google/link`는
서명·발급자·대상·만료·이메일 인증을 확인합니다. 직원의 비밀번호 로그인은 `POST /auth/desktop/login`도 지원합니다.
`POST /auth/desktop/authorize`가 발급한 코드는 60초 동안 한 번만 유효합니다.
`POST /auth/desktop/token`에서 같은 포트와 S256 검증값, 유효한 원본 세션을 확인합니다.
시연 전용 `/admin/demo/scenarios`는 메모리에서만 동작하며 실제 차량과 고객 호출을 변경하지 않습니다.
