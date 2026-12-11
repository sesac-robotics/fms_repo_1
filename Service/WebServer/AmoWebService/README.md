# 고객 Web Service와 Admin Web

두 게이트웨이는 같은 Python Main Control에 연결합니다. 고객 API는 IF-02, 관리자 API는 IF-03을 사용합니다.
브라우저와 Android 앱은 PostgreSQL에 직접 연결하지 않습니다.

## Admin Web

- **시연**은 저장소 루트에서 `./demo`를 실행합니다. 차량 네 대와 조회·관리 자료는 메모리에만 남습니다.
  일회용 링크를 사용하며 차량 제어 명령과 실제 결제를 보내지 않습니다.
- **일반 모드**는 [V27까지 적용한 개발 DB](../../AMOMainServer/AmoDB/README.md)와
  [Main Control](../../AMOMainServer/AmoMainControlService/README.md)이 필요합니다.
  저장소 루트에서 `./admin-web`을 실행한 뒤 [관리자 화면](http://127.0.0.1:18090)을 엽니다.
  직원 TCP 포트는 `AMO_FMS_PORT`(기본 18087), 웹 포트는 `AMO_ADMIN_WEB_PORT`(기본 18090)로 정합니다.
  이 명령은 웹을 빌드하고 로컬 HTTP만 시작합니다. DB 이관이나 계정 생성은 실행하지 않습니다.

이미 교실 서버가 기본 포트를 사용한다면 교실 프로세스를 중지하지 않습니다.
별도 개발 환경에서 Python 직원 TCP가 19087로 설정된 경우 `AMO_FMS_PORT=19087 AMO_ADMIN_WEB_PORT=19090 ./admin-web`처럼
비어 있는 웹 포트를 지정합니다. 이 경우 웹 주소는 `http://127.0.0.1:19090`입니다.

[기존 Vue 화면](https://github.com/sesac-robotics/fms_repo_1/tree/f73221aaf6b8a646d4cca6ae001451c1fca60be5/Server/WebServer/AmoWebService/frontend/admin)을 기반으로 합니다.
기존 직원 계정으로 로그인합니다. 신규 신청은 승인 대기 상태입니다. 관리자는 회원 권한과 메뉴를 변경하고 감사 기록을 확인합니다.
담당자는 운행·이벤트·명령·시험 이력을 조회합니다. 차량 조작은 FMS에서 수행합니다.
직원 토큰은 현재 탭에만 저장합니다. 공동 컴퓨터에서는 사용 후 로그아웃합니다.

Google 로그인을 쓸 때만 Main Control 환경에 공개 웹 클라이언트 ID인 `AMO_GOOGLE_WEB_CLIENT_ID`를 지정합니다.
Google에 등록한 JavaScript 출처와 브라우저의 프로토콜·호스트·포트가 일치해야 합니다.
비밀번호 로그인 후 설정에서 같은 이메일의 Google 계정을 연결합니다. 연결된 고객의 직원 권한은 별도 계정으로 승인합니다.
연결을 확인할 수 없으면 로그인은 거부됩니다. 개인 계정이나 비밀값을 저장소에 추가하지 않습니다.

## Android 고객 게이트웨이

Main Control과 Web Service는 같은 호스트에서 실행합니다. 기본 고객 HTTP 포트는
18085, Main Control의 고객 전용 TCP 포트는 18086입니다. 두 프로세스에 같은
`AMO_PASSENGER_TCP_PORT` 값을 지정할 수 있습니다. 운영 환경의 고객 HTTP는 HTTPS
종단 뒤에 배치합니다.

저장소 루트에서 다음 명령으로 Web Service를 시작합니다. Main Control의 잠금 파일을
사용하므로 FastAPI와 uvicorn의 검증 버전이 같습니다.

```sh
uv run --locked --project Service/AMOMainServer/AmoMainControlService \
    uvicorn --app-dir Service/WebServer/AmoWebService gateway:app \
    --host 127.0.0.1 --port 18085
```

통합 테스트는 임시 PostgreSQL에 고객 계정과 연결된 사용자 행을 만들고 로그인·호출·
재시도·이력 격리를 검증합니다. 로컬 모의 운행에 교실 데이터베이스를 사용하지 않습니다.
일반 Android 앱은 고객 이메일과 비밀번호로 로그인합니다.
