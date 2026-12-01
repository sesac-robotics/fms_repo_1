# AMO AI Interface — 직접 UDP

Pinky가 보낸 JPEG 조각을 AI Interface가 재조립하고, 같은 JPEG를 Vision 3곳에 HTTP로 전달한다. 실시간 실행에서는 미완성 사진을 기한이 지나거나 더 새 사진이 시작되면 버리며, 자동 재전송 없이 다음 사진을 계속 받는다.

처음 실행하기 전에 [Vision 1 이미지와 카메라 보정 준비](vision/driving_perception/README.md)를 확인한다.

## Pinky 1대 실행

노트북에는 Docker Compose와 SSH 클라이언트가, Pinky에는 Python 3과 `rpicam-vid`가 필요하다. 두 기기를 같은 Wi‑Fi에 연결한다. 이 폴더에서 아래를 실행한다.

```bash
bash run.sh 192.168.4.14 --robot-id pinky_de7b --pinky-host pinky@192.168.4.1 --frames 30
```

`192.168.4.14`는 노트북 IP, `192.168.4.1`은 Pinky IP의 예시다. `run.sh`는 컨테이너를 띄운 뒤 송신 코드를 Pinky의 `/tmp/amo-ai-udp`에 복사한다. 카메라는 5 FPS로 촬영하고 Vision 전달 대상 사진은 Pinky의 `/tmp/amo-ai-udp/live.jpg`에도 저장한다. `--frames 30`을 빼면 `Ctrl+C`를 누를 때까지 전송한다.

```bash
docker compose logs -f --tail 20 ai-interface driving-perception traffic-rules direction-recognition
```

- `UDP live received`는 AI Interface에서 JPEG 재조립을 완료한 기록
- `HTTP Vision results … 1:OK 2:OK 3:OK`는 같은 프레임을 Vision 3곳에서 확인한 기록
- 미리보기는 `http://127.0.0.1:18080/preview.mjpg`에서 확인할 수 있다. `ffplay`가 설치돼 있으면 창이 자동으로 열리며 `--no-preview`로 끌 수 있다.
- 실시간 전송에 지연 측정을 추가할 때는 실행 명령에 `--measure-udp`를 붙인다.

### 차선 결과를 같은 Pinky에서 확인하기

Pinky와 노트북을 같은 네트워크에 연결한 뒤 이 폴더에서 실행한다. `--lane-results`는 Vision 1의 차선 JSON을 사진을 보낸 Pinky의 UDP 소켓으로 돌려준다.

```bash
bash run.sh 192.168.4.14 --robot-id pinky_de7b --pinky-host pinky@192.168.4.1 --frames 30 --lane-results
```

별도로 AI Interface를 띄우고 `--sender-only`로 연결할 때는 Compose 시작 명령에도 `AMO_PINKY_LANE_RESULTS=1`을 설정한다.

Pinky 송신기의 터미널에 `Pinky 차선 결과`와 함께 차량 ID, 프레임 ID, `lane` JSON이 출력된다. 실제 차선 좌표를 보려면 [차량별 카메라 보정](vision/driving_perception/README.md#카메라-보정)이 필요하다. 보정 파일 없이도 `valid: false`와 `CALIBRATION_REQUIRED`가 돌아오는지 확인할 수 있다. 수신 확인용 결과이며 Pinky 모터 제어에는 연결되지 않는다.

## Pinky 여러 대 실행

모든 기기가 공통 네트워크에 있는 상태에서 첫 명령을 노트북에서 한 번 실행한다. 두 번째 명령은 차량별로 고유 ID와 IP를 넣어 별도 터미널에서 실행한다.

```bash
AMO_UDP_BIND=192.168.4.14 docker compose up -d --build --wait
bash run.sh 192.168.4.14 --sender-only --robot-id pinky_de7b --pinky-host pinky@192.168.4.1
```

각 차량의 처리 여부는 로그의 `robot=` 값으로 확인한다. 실행을 마치면 송신 스크립트를 종료하고 `docker compose down`을 실행한다.
