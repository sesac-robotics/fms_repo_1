# HTTP 계약

고객 앱 API 및 AI 판독·관측 API의 요청과 응답을 관리합니다.

## 연동 범위

각 API의 호출 주체, 인증 방식, 버전, 데이터 제한, 오류와 재시도 기준을 명시합니다.

## 통합 전 검증

제공자와 소비자가 같은 예제로 정상·오류 응답을 검증하고 민감한 정보는 예제에서 제외합니다.

## 고객 호출

고객 HTTP 기본 포트는 18085입니다. [Web Service](../../Service/WebServer/AmoWebService/README.md)는 [고객 TCP](../tcp/README.md)를 사용합니다. 배포 시 HTTPS를 적용합니다.

| 경로 | 입력과 결과 |
| --- | --- |
| `GET /api/health` | 서버 상태 |
| `POST /api/auth/login` | 기존 계정의 `email`, `password` → `token`, `expiresAt`, `user` |
| `GET /api/auth/me` | 본인 프로필 |
| `POST /api/auth/logout` | 세션 종료, 204 |
| `POST /api/rides` | `pickup`, 서비스별 입력, 1~128자의 `idempotencyKey`, 선택 항목 `calledAt` → 201과 `ride` |
| `GET /api/me/trips` | 본인의 최신 호출부터 담은 `trips` |
| `POST /api/rides/rental/destination` | `requestId`, `destination` → 200과 `ride` |
| `POST /api/rides/rental/return` | `requestId` → 200과 `ride` |

상태 확인과 로그인 외에는 고객 Bearer 토큰이 필요합니다. 같은 고객과 키로 같은 요청을 재시도하면 같은 호출 ID를 돌려줍니다. 서비스, 구간 또는 대여 시간이 바뀌면 409입니다. 상위 서버 연결 실패는 502, 8초 초과는 504입니다. 운행 서비스가 없으면 호출과 이력에 503을 반환합니다.

### 서비스 선택

정류장은 S1~S4 중 하나입니다. `serviceType`을 생략하면 기존과 같이 편도 택시를 호출합니다.

| `serviceType` | 서비스별 입력 | 운행 흐름 |
| --- | --- | --- |
| `ONE_WAY` | 서로 다른 `pickup`, `destination` | 승차 확인 후 목적지에서 하차합니다. |
| `RENT` | `pickup`, `rentalDurationS`(정수 60·120·180초). 목적지는 생략합니다. | 차량 인수 후 시간을 계산하고 목적지를 선택합니다. 정차 후 하차를 확인합니다. |
| `CARGO` | 서로 다른 `pickup`, `destination` | 화물차고지에서 상차·결착 후 집하와 배송을 마치고 카트를 분리합니다. |

PostgreSQL과 시연 모드 모두 세 서비스를 지원합니다. 차량 연결이 없으면 배차 대기(`WAITING_DISPATCH`)로 저장합니다. 서비스와 입력의 조합이 맞지 않으면 400, 자료형이나 정류장 코드가 잘못되면 422입니다.

`ride`, `trips[]`, [관제 현황](../tcp/README.md)의 `requests[]`에서 `serviceType`, `servicePhase`, `rentalDurationS`, `rentalRemainingS`를 확인합니다. 대여 시간 단위는 초입니다. 일반 운행은 실제 UTC 만료 시각, 모의 운행은 시뮬레이션 경과 시간을 사용합니다. 인수 전에는 남은 시간과 목적지가 `null`입니다. 조기 반납 시 남은 초가 보존됩니다. 다른 서비스의 두 시간 값은 `null`입니다.

- `status`는 기존 호출 상태를 유지합니다. `servicePhase`는 배차 전과 종료 후에는 호출 상태, 배차 중에는 확인된 차량의 작업 단계입니다.
- 승객은 `TO_PICKUP → WAIT_BOARDING → TO_DEST`를 거칩니다. 목적지에서 택시는 `STOPPED_WAIT`, 대여는 `RETURN_WAIT`로 표시합니다.
- 화물은 `TO_CARGO_DEPOT → COUPLE_WAIT → TO_PICKUP → WAIT_HANDOFF → IN_TRANSIT → DELIVERING → TO_DECOUPLE → DECOUPLE_WAIT` 순서입니다. 분리와 일반 주행 설정 복귀까지 확인해야 배차를 마칩니다.

### 일반 운행의 렌터카 인수와 반납

본인 호출에만 고객 토큰을 사용합니다. `requestId`는 양의 호출 번호 또는 숫자 문자열입니다.

1. IF-09 승차가 확인되면 `status=IN_PROGRESS`가 됩니다. 목적지가 비어 있고 시간이 남아 있으면 출발지와 다른 정류장을 한 번 선택합니다. 예를 들어 `{"requestId":"123","destination":"S3"}`을 보냅니다.
2. 반납은 `{"requestId":"123"}`을 보냅니다. 응답과 고객 이력의 `rentalReturnRequested=true`로 접수를 확인합니다. 운행 중이면 다음 정차까지 기다립니다. 인수 지점에서도 목적지 선택 전 반납할 수 있습니다.
3. 반납 요청 또는 시간 만료 후 정차 상태에서 IF-09 하차 확인을 받아야 완료됩니다. 같은 요청을 다시 보내도 이동 명령은 늘어나지 않습니다.

본인 호출이 아니면 404, 단계가 맞지 않으면 409 `RENTAL_CONFLICT`입니다. 자동 시연에서는 목적지와 반납을 시뮬레이터가 처리합니다.

### 배정 차량 위치

`ride`와 `trips[]`에는 `vehicleNo`와 `vehiclePosition`이 있습니다. 로그인한 고객 본인의 `ASSIGNED`, `IN_PROGRESS` 호출에 연결된 현재 배차만 조회할 수 있습니다. 배차가 끝나면 두 값은 `null`입니다.

- `vehiclePosition`은 `mapId`, `mapVersion`, `xM`, `yM`, `yawRad`(없으면 `null`), `reportedAt`(Main Control이 상태를 받은 UTC 시각, ISO 8601)을 담습니다. [F-17](../../maps/README.md)에서는 좌하단이 원점이고 오른쪽과 위쪽이 각각 x, y 양의 방향입니다. 거리는 m, 방향은 rad입니다.
- `remainingDistanceMeters`는 메모리 시연에서 택시의 목적지 이동(`TO_DEST`)과 화물 운송(`IN_TRANSIT`) 중에만 제공되는 남은 거리(m)입니다. 해당 배차의 F-17 경로 길이에서 이미 주행한 거리를 뺍니다. 배차나 위치가 유효하지 않거나 운행이 중지·종료됐을 때, 렌터카 이용 중 또는 경로가 확인되지 않았을 때는 `null`입니다.
- 첫 상태 보고 전, 연결 단절, 배차 불일치, 지도 정보 누락 또는 마지막 위치 수신 후 3초가 지나면 위치는 `null`입니다. 명령 응답과 상태 전이 이벤트는 위치의 유효 시간을 갱신하지 않습니다.

### 고객 정류장 도착 예상 시간

택시·렌터카·화물의 `ride`와 `trips[]`는 이동 중인 다음 고객 정류장의 예상 시간을 제공합니다. 정류장 도착과 탑승 여부는 실제 상태 전이로 확인합니다.

| 필드 | 의미 |
| --- | --- |
| `arrivalTarget` | `PICKUP`은 승차·인수·집하 지점, `DESTINATION`은 하차·반납을 위한 목적지 또는 배송 지점입니다. |
| `arrivalEtaS` | `vehiclePosition.reportedAt` 시점부터 남은 실제 주행 시간입니다. 초 단위 양의 정수로 올림합니다. |

- 같은 위치 보고를 다시 조회해도 기준 시각과 예상 초는 바뀌지 않습니다. 고객 앱에서 `reportedAt` 이후 경과한 실제 초를 한 번만 차감합니다. 표시 시간이 0에 도달해도 도착 처리하지 않습니다.
- 시뮬레이터는 남은 차로 구간별 거리와 주행 속도·구역별 제한 속도 중 낮은 값을 사용합니다. 발표용 `./demo`는 2배속이므로 계산한 시간을 2로 나눕니다. 일반 시뮬레이션은 1배속입니다. 렌터카의 `rentalRemainingS`는 별도의 대여 시간입니다.
- 일반 차량의 IF-05에는 경로 잔여 거리가 없습니다. 현재 위치에서 승인된 목표 정류장까지 배차용 차로 그래프와 설정 속도로 근사합니다. 신호 대기와 향후 정차·인계 시간은 예상 시간에 포함하지 않습니다.
- 현재 배차와 이동 명령이 일치하고 유효한 위치가 있어야 합니다. 연결 끊김, 위치 보고 후 3초 초과, 정지·재시작 승인 대기, 신호 대기 중 속도 0, 탑승·화물 인계, 차고 이동, 운행 종료 시 두 필드가 모두 `null`입니다. 새 이동 보고가 오면 다시 계산합니다.

## 내부 승하차 판정 · IF-09

[AI Interface](../../Service/AMOAIServer/AMOAIInterface/passenger.py)가 내부 HTTP `POST /internal/vision/observations`에 `X-AMO-Vision-Key`를 보냅니다. 이 경로는 고객과 관제 TCP에서 허용하지 않습니다.

- `kind=BOARDING`, `checkKind=BOARDING|ALIGHTING`, `result=CONFIRMED|MISMATCH|UNKNOWN`을 사용합니다.
- `vehicleId`, `tripId`(호출 ID), `profileUserId`가 현재 배정과 일치해야 합니다. 사용자 대조용 `profileUserId`는 이 모의 시험에서 추가한 필드입니다.
- `observationKey`와 `resultKey`는 재전송 시 유지합니다. `observedAt`과 `checkedAt`은 시간대가 있는 ISO 8601 값입니다. 대기 시작 전, 미래 또는 5초가 지난 새 판정은 거절합니다.
- 성공과 동일한 재전송은 204, 인증 실패는 401, 키 충돌·잘못된 시점·다른 배정은 409, 형식 오류는 422입니다. 확인 판정만 운행을 진행합니다. 이 경로는 영상과 얼굴 원본을 받지 않습니다.


## 내부 화물 판정 · IF-13 연동 경로

차량 연결과 `AMO_CARGO_KEY`가 있는 Main Control에서만 `POST /internal/cargo/observations`를 사용합니다. 신뢰된 인계 장치가 `X-AMO-Cargo-Key`를 전송합니다. 고객·관제용 TCP에는 이 경로가 없습니다. 키는 승하차 판정과 다르게 설정합니다.

- `vehicleId`, `dispatchId`는 현재 배차의 양의 정수입니다. `cartId`, `observationKey`는 영문·숫자·마침표·밑줄·콜론·하이픈 1~96자로 구성합니다. `observedAt`은 시간대가 있는 ISO 8601 시각입니다.
- `place`와 `step`은 아래 순서를 따릅니다. 장치에서 실제 확인한 결과만 전송하고, 같은 카트를 사용합니다. 해당 이동의 도착 보고와 명령 완료가 모두 필요합니다.

| `place` | `step` 순서 |
| --- | --- |
| `CARGO_LOAD` | `CARGO_LOADED`, `CART_COUPLED`, `LOADED_PROFILE_SET` |
| 고객의 집하 정류장 | `CARGO_PICKED_UP` |
| 고객의 배송 정류장 | `CARGO_DELIVERED` |
| `CARGO_UNLOAD` | `CART_DECOUPLED`, `NORMAL_PROFILE_SET` |

성공과 동일한 판정 재전송은 204입니다. 인증 실패는 401, 형식 오류는 422입니다. 배차·카트·장소·순서가 다르거나 키 재사용 내용이 다르면 409입니다. 미래 또는 5초가 지난 새 관측도 거부합니다.
