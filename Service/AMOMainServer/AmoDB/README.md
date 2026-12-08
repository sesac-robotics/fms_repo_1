# Amo DB

Main Control에서 사용하는 PostgreSQL 스키마와 Flyway 마이그레이션을 관리합니다.
운영 데이터, 백업, 인증 정보는 저장소 밖에 보관합니다.

## 기존 마이그레이션

[보존 커밋 f73221a](https://github.com/sesac-robotics/fms_repo_1/tree/f73221aaf6b8a646d4cca6ae001451c1fca60be5/Server/AMOMainServer/AmoDB/migrations)의
V1–V25 SQL 25개를 파일명과 내용 그대로 이식했습니다. 적용한 SQL을 수정하면 기존 Flyway 체크섬과 달라지므로 변경은 새 버전으로 추가합니다.

- 본체는 `migrations/` 바로 아래의 SQL 16개입니다. 버전 번호 사이에 빈 구간이 있습니다.
- 강의실 구성은 본체와 `migrations/demo/`의 9개(V5, V6, V8, V11, V12, V15, V17, V20, V21)를 함께 사용합니다.
- V14는 이름에 `demo`가 들어가지만 V19가 그 테이블을 참조하므로 본체에 포함됩니다.
- V25는 이미 등록한 차량에 기체 식별자를 연결합니다. 차량이 없는 새 본체 DB에서는 식별자 행이 생기지 않습니다.

Flyway는 하위 폴더도 검색합니다. 본체만 적용할 때는 원본 폴더 전체를 지정하지 말고 최상위 SQL만 별도 경로에 복사합니다.
기존 DB는 최초 설치와 동일한 구성을 유지하고, 업그레이드는 격리된 복원본에서 먼저 검증합니다.
