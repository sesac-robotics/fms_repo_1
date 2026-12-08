# Main Control

Python으로 호출 접수, 배차, 운행 상태 전이와 권한을 관리합니다. 업무 규칙과 외부 입출력을 분리합니다.

## 연동 범위

Admin과 Web Service는 TCP, AI Interface는 HTTP, 차량·차고·신호는 ROS 2로 연결합니다. 이 서비스만 PostgreSQL에 직접 접근합니다.

## 통합 전 검증

중복 배차 방지, 권한 검사, 연결 단절, 재연결 시 이전 명령의 재실행 방지를 검증합니다.
