# AMoDE · 자율주행 관제 시스템

이 브랜치는 SW Architecture 개발용 도면을 기준으로 다시 구성한 통합 작업 공간입니다.
현재는 구성 요소의 책임과 검증 절차를 정의한 단계입니다. 앱과 서버, 장치 구현은 검증한 단위로 추가합니다.
재구성 전 실행 코드와 당시 문서는 [보존 태그](https://github.com/sesac-robotics/fms_repo_1/tree/archive/pre-reconstruction)에서 확인할 수 있습니다.

## 개발 순서

1. 재구성 PR이 병합되면 최신 `dev`에서 작업 브랜치를 만듭니다. 기존 개발 브랜치의 작업은 그대로 이어갈 수 있습니다.
2. 기존 코드를 옮길 때는 출처 커밋을 기록하고 검증한 코드와 계약, 테스트만 새 경로로 옮깁니다. 이전 브랜치 전체를 병합하지 않습니다.
3. 구성 요소별 PR의 대상을 `dev`로 지정합니다. 담당자는 변경 내용과 시험 결과, 미검증 항목을 확인합니다.
4. 통합 시나리오와 필요한 실물 시험을 통과한 뒤 Git 담당자가 별도 `dev` → `main` PR을 검토해 배포합니다.

## 구성 요소

관제와 관리는 PyQt6 앱 하나로 통합합니다. 고객 화면은 Android 앱에서 제공합니다.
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
