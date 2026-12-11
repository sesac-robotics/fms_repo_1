# AMoDE · 자율주행 관제 시스템

이 저장소는 SW Architecture 개발용 도면을 기준으로 구성했습니다. 검증한 구성 요소를 `dev`에서 통합하고, 팀이 승인한 버전을 `main`에 반영합니다.
재구성 전 실행 코드와 당시 문서는 [보존 태그](https://github.com/sesac-robotics/fms_repo_1/tree/archive/pre-reconstruction)에서 확인할 수 있습니다.

## 실시간 시연

저장소 루트에서 `./demo`를 실행합니다. 차량 4대로 **택시 → 렌터카 → 화물**을 반복합니다.
Android 앱과 PyQt 관제, 기존 Vue 화면을 복원한 **Admin Web**이 같은 Python 서버에 연결됩니다.

Android와 Admin Web은 간단한 도로 지도를, FMS는 정밀 도면을 보여 줍니다.
[공유 지도 원본](maps/amode_map/f17_features.py)에서 위치와 버전을 바꾸면 다음 빌드에 함께 반영됩니다.
Android에서 내 차량의 이동을 보고, 관제와 웹 지도에서 차량을 눌러 운행 정보를 확인합니다.
웹에서는 계정·권한과 메뉴도 관리합니다. 차량 명령은 관제에서 보냅니다. 운행이 끝난 차량은 차고로 돌아가 충전합니다.
관제 창을 닫으면 시연이 끝납니다.

[준비 사항과 조작법](tests/integration/README.md) · 교실 데이터와 실차는 사용하지 않습니다.

## PostgreSQL로 일반 모드 실행

기존 개발 DB의 [V27 적용 상태](Service/AMOMainServer/AmoDB/README.md)를 확인하고
[Main Control](Service/AMOMainServer/AmoMainControlService/README.md)과
[고객 게이트웨이](Service/WebServer/AmoWebService/README.md)를 실행합니다.
같은 컴퓨터에서 `./admin-web`을 실행하고 [관리자 화면](http://127.0.0.1:18090)을 엽니다.
기존 관리자 계정으로 로그인합니다. 가입 신청은 관리자가 승인한 뒤 사용할 수 있습니다.

일반 Android 앱에서도 택시·렌터카·화물을 선택합니다. 배차할 차량이 없으면 호출은 대기합니다.
시연 명령은 이 DB를 사용하지 않습니다. 교실 서버의 재시작과 DB 변경은 별도 작업입니다.

## 6단계 연동 시험

저장소 루트에서 `bash tests/integration/fleet/run.sh`를 실행합니다.
차량 4대 중 한 대가 S1에서 승객을 태우고 S2를 거쳐 차고로 돌아옵니다.
[준비 사항과 결과 확인](tests/integration/README.md) · 실차 구동 없음

## Git 작업 순서

1. 최신 `dev`에서 개인 작업 브랜치(`feature/*`)를 만듭니다. 기존 브랜치에서 진행 중인 작업은 그대로 이어갈 수 있습니다.
2. 변경한 기능을 로컬에서 테스트하고 작업 브랜치에만 커밋과 푸시를 합니다.
3. `dev`를 대상으로 PR을 열고 변경 내용, 테스트 결과와 확인하지 못한 항목을 적습니다. 팀원이 코드를 검토하고 필요한 테스트를 직접 실행한 뒤 `dev`에 병합합니다.
4. 팀이 통합 결과와 필요한 실물 시험 결과를 확인하고 배포를 승인하면 Git 담당자가 `dev` → `main` PR을 병합합니다. `main`에 직접 푸시하지 않습니다.

기존 브랜치의 코드를 옮길 때는 출처 커밋을 기록하고 검증한 코드와 관련 계약, 테스트만 새 경로로 옮깁니다.
[로컬 검사 명령](docs/checks.md)은 개발자와 AI 도구가 필요에 따라 직접 실행할 수 있습니다.

## 구성 요소

이 브랜치의 관제 클라이언트는 PyQt6, 고객 앱은 Android입니다. Admin Web은 별도 관리자 화면입니다.
Main Control과 Web Service는 Python을 사용합니다. 실제 차량 구동은 기본적으로 비활성입니다.

| 구분 | 구성 요소 | 위치 |
| --- | --- | --- |
| UI | [AMO Admin](UI/MainControllerPC/AMOAdmin/README.md) | `UI/MainControllerPC/AMOAdmin` |
| UI | [고객 앱](UI/UserMobile/AndroidApp/README.md) | `UI/UserMobile/AndroidApp` |
| Service | [Main Control](Service/AMOMainServer/AmoMainControlService/README.md) | `Service/AMOMainServer/AmoMainControlService` |
| Service | [Amo DB](Service/AMOMainServer/AmoDB/README.md) | `Service/AMOMainServer/AmoDB` |
| Service | [Web Service](Service/WebServer/AmoWebService/README.md) | `Service/WebServer/AmoWebService` |
| Service | [AI Interface](Service/AMOAIServer/AMOAIInterface/README.md) | `Service/AMOAIServer/AMOAIInterface` |
| Service | [Vision](Service/AMOAIServer/Vision/README.md) | `Service/AMOAIServer/Vision` |
| Equipment | [Camera Streamer](Equipment/AMOVehicle/AmoControlBoard/CameraStreamer/README.md) | `Equipment/AMOVehicle/AmoControlBoard/CameraStreamer` |
| Equipment | [Driving Controller](Equipment/AMOVehicle/AmoControlBoard/DrivingController/README.md) | `Equipment/AMOVehicle/AmoControlBoard/DrivingController` |
| Equipment | [Depot Controller](Equipment/AMODepot/DepotServer/DepotController/README.md) | `Equipment/AMODepot/DepotServer/DepotController` |
| Equipment | [Parking Controller](Equipment/AMODepot/ParkingStationKit/ParkingControlBoard/ParkingController/README.md) | `Equipment/AMODepot/ParkingStationKit/ParkingControlBoard/ParkingController` |
| Equipment | [Charging Controller](Equipment/AMODepot/ChargingStationKit/ChargingControlBoard/ChargingController/README.md) | `Equipment/AMODepot/ChargingStationKit/ChargingControlBoard/ChargingController` |
| Equipment | [LED Controller](Equipment/SignalKit/SignalController/LEDController/README.md) | `Equipment/SignalKit/SignalController/LEDController` |
| interfaces | [ROS 2 공용 인터페이스](interfaces/amo_msgs/README.md) | `interfaces/amo_msgs` |
| interfaces | [TCP 계약](interfaces/tcp/README.md) | `interfaces/tcp` |
| interfaces | [HTTP 계약](interfaces/http/README.md) | `interfaces/http` |
| maps | [공유 지도](maps/README.md) | `maps` |
| docker | [배포 환경](docker/README.md) | `docker` |
| tests | [통합 검증](tests/integration/README.md) | `tests/integration` |

## 작업 기준

[개발 및 검증 규칙](AGENTS.md) · [아키텍처와 연동 쟁점](docs/architecture.md) · [브랜치 작업 절차](docs/workflow.md)
