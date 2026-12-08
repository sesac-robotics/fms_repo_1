# amo_main_control (Python Main Control · FMS)

12/7 결정에 따라 Java Main Control을 Python(FastAPI)으로 처음부터 다시 만든다.
설계는 Confluence의 [Main Control Python 설계](https://k8c1.atlassian.net/wiki/spaces/K8C1sesac/pages/23527524),
업무 규칙은 [FMS 동작 명세](https://k8c1.atlassian.net/wiki/spaces/K8C1sesac/pages/22544428)를 따른다.

## 구조

| 폴더 | 내용 |
| --- | --- |
| `amo_main_control/domain/` | 상태 머신, 배차 규칙, 보고 대조, 배터리 규칙. DB·네트워크·ROS를 모른다 |
| `amo_main_control/application/` | 유스케이스(호출 접수, 배차, 보고 처리)와 포트(Protocol) |
| `amo_main_control/adapters/` | 포트의 실제 구현: HTTP(FastAPI), mock 차량. DB·ROS는 다음 단계 |

## 실행

```bash
uv sync
uv run pytest
uv run ruff format --check . && uv run ruff check .
uv run amo-main-control          # http://127.0.0.1:18085/api/health
```

차량 모션은 기본으로 꺼져 있다. 지금 단계는 mock 차량으로만 동작한다.
