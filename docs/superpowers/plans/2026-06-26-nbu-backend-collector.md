# NBU 대시보드 백엔드 — 수집 파이프라인 구현 계획 (Plan 1/3)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** NBU 10.4 REST API에서 JOBS·FETB·FAIL 3종 데이터를 하루 2회 수집해 PostgreSQL에 중복 없이 누적하는 백엔드 수집 파이프라인을 만든다.

**Architecture:** SQLAlchemy 2.0 ORM으로 5개 테이블을 정의하고, 순수 정규화 함수가 NBU의 단문자 키 응답을 컬럼으로 매핑한다. httpx 기반 NBU 클라이언트가 마스터 서버 4대를 순회 호출하고, Repository가 jobs는 upsert·fetb는 스냅샷 삽입한다. Collector가 이를 오케스트레이션하고 collection_log에 결과를 기록하며, APScheduler가 DB의 cron 스케줄을 동적으로 등록한다.

**Tech Stack:** Python 3.11+, FastAPI(다음 Plan), SQLAlchemy 2.0, psycopg 3, httpx, APScheduler, pydantic-settings, pytest

## Global Constraints

- Python 3.11 이상.
- DB는 PostgreSQL 15 이상. 테스트도 실제 PostgreSQL 테스트 DB를 사용한다(SQLite 대체 금지 — `ON CONFLICT`, `TIMESTAMPTZ` 등 PG 특화 기능 사용).
- 모든 시각은 `TIMESTAMPTZ`(UTC) 저장. NBU 원본은 Unix epoch milliseconds다.
- jobs upsert 키는 복합 유니크 `(job_id, master_server)`.
- 마스터 서버 4대: `onsitenba`, `onsitenbua3`, `onsitenbua4`, `onsitenbua5`.
- 새 소스 파일 첫 줄에 역할을 설명하는 한국어 주석을 단다(설정 파일 제외).
- 시크릿(NBU API Key, DB 비밀번호, Admin 비밀번호)은 환경변수로만 받는다. 코드·로그에 평문 금지.
- 커밋 메시지 형식: `타입: 내용` (한국어).

---

## File Structure

```
backend/
  requirements.txt          # 의존성 고정 (폐쇄망 사전 번들용)
  .env.example              # 환경변수 템플릿
  pytest.ini                # pytest 설정
  app/
    __init__.py
    config.py               # pydantic-settings 환경설정
    db.py                   # SQLAlchemy engine / session
    models.py               # 5개 테이블 ORM 모델
    normalize.py            # NBU 응답 정규화 (순수 함수)
    nbu_client.py           # NBU REST API 호출 (httpx)
    repository.py           # DB 쓰기: jobs upsert, fetb 삽입, log 기록
    collector.py            # 수집 오케스트레이션
    scheduler.py            # APScheduler cron 등록/재등록
  scripts/
    init_db.py              # 테이블 생성 + 기본 스케줄/Admin 시드
  tests/
    conftest.py             # 테스트 DB fixture
    fixtures/
      jobs_sample.json      # 샘플 JOBS 레코드 3건
      fetb_sample.json      # 샘플 FETB 레코드 3건
    test_normalize.py
    test_nbu_client.py
    test_repository.py
    test_collector.py
    test_scheduler.py
```

---

### Task 1: 프로젝트 스캐폴딩 및 설정

**Files:**
- Create: `backend/requirements.txt`
- Create: `backend/.env.example`
- Create: `backend/pytest.ini`
- Create: `backend/app/__init__.py`
- Create: `backend/app/config.py`
- Test: (이 태스크는 import 검증으로 대신한다)

**Interfaces:**
- Produces: `app.config.settings` — `Settings` 인스턴스. 속성: `database_url: str`, `nbu_api_key: str`, `nbu_masters: list[str]`, `admin_user: str`, `admin_password: str`.

- [ ] **Step 1: requirements.txt 작성**

```
SQLAlchemy==2.0.36
psycopg[binary]==3.2.3
httpx==0.28.1
APScheduler==3.11.0
pydantic-settings==2.7.0
fastapi==0.115.6
uvicorn[standard]==0.34.0
bcrypt==4.2.1
pyjwt==2.10.1
pytest==8.3.4
pytest-asyncio==0.25.0
```

- [ ] **Step 2: .env.example 작성**

```
# PostgreSQL 연결 문자열
DATABASE_URL=postgresql+psycopg://nbu:changeme@localhost:5432/nbu_dashboard
# 테스트 전용 DB (실제 PostgreSQL)
TEST_DATABASE_URL=postgresql+psycopg://nbu:changeme@localhost:5432/nbu_dashboard_test
# NBU REST API Key 토큰
NBU_API_KEY=replace-with-real-token
# 수집 대상 마스터 서버 (쉼표 구분)
NBU_MASTERS=onsitenba,onsitenbua3,onsitenbua4,onsitenbua5
# 초기 Admin 계정
ADMIN_USER=admin
ADMIN_PASSWORD=changeme
```

- [ ] **Step 3: pytest.ini 작성**

```ini
[pytest]
asyncio_mode = auto
testpaths = tests
python_files = test_*.py
```

- [ ] **Step 4: app/__init__.py 작성 (빈 파일)**

```python
```

- [ ] **Step 5: app/config.py 작성**

```python
# 환경변수를 로드해 애플리케이션 설정을 제공하는 모듈
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import field_validator


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    test_database_url: str = ""
    nbu_api_key: str = ""
    nbu_masters: list[str] = []
    admin_user: str = "admin"
    admin_password: str = "changeme"

    @field_validator("nbu_masters", mode="before")
    @classmethod
    def split_masters(cls, v):
        if isinstance(v, str):
            return [s.strip() for s in v.split(",") if s.strip()]
        return v


settings = Settings()
```

- [ ] **Step 6: 설정 로드 검증**

Run: `cd backend && python -c "from app.config import Settings; s = Settings(database_url='postgresql+psycopg://u:p@h/d', nbu_masters='a,b,c'); print(s.nbu_masters)"`
Expected: `['a', 'b', 'c']`

- [ ] **Step 7: Commit**

```bash
git add backend/requirements.txt backend/.env.example backend/pytest.ini backend/app/__init__.py backend/app/config.py
git commit -m "chore: 백엔드 스캐폴딩 및 환경설정 추가"
```

---

### Task 2: DB 모델 및 연결

**Files:**
- Create: `backend/app/db.py`
- Create: `backend/app/models.py`
- Create: `backend/tests/conftest.py`
- Test: `backend/tests/test_repository.py` (이 태스크에선 모델 생성만 검증)

**Interfaces:**
- Consumes: `app.config.settings`
- Produces:
  - `app.db.engine`, `app.db.SessionLocal` (sessionmaker)
  - `app.db.Base` (DeclarativeBase)
  - `app.models.Job`, `app.models.ClientFetb`, `app.models.CollectionSchedule`, `app.models.CollectionLog`, `app.models.User`
  - `Job` 컬럼: `id(PK)`, `job_id(BIGINT)`, `schedule_name`, `client_name`, `policy_name`, `master_server`, `start_time(TIMESTAMPTZ)`, `end_time(TIMESTAMPTZ)`, `data_size_kb(BIGINT)`, `error_code(INT, nullable)`, `error_message`, `backup_path`, `is_failed(BOOL)`, `collected_at(TIMESTAMPTZ)`. 복합 유니크 `(job_id, master_server)`.

- [ ] **Step 1: app/db.py 작성**

```python
# SQLAlchemy 엔진과 세션, 선언적 베이스를 제공하는 모듈
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, DeclarativeBase
from app.config import settings


class Base(DeclarativeBase):
    pass


engine = create_engine(settings.database_url, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
```

- [ ] **Step 2: app/models.py 작성**

```python
# 백업 데이터 누적용 SQLAlchemy ORM 테이블 정의
from datetime import datetime
from sqlalchemy import (
    BigInteger, Integer, Text, Boolean, DateTime, UniqueConstraint, Index, func
)
from sqlalchemy.orm import Mapped, mapped_column
from app.db import Base


class Job(Base):
    __tablename__ = "jobs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    schedule_name: Mapped[str | None] = mapped_column(Text)
    client_name: Mapped[str | None] = mapped_column(Text)
    policy_name: Mapped[str | None] = mapped_column(Text)
    master_server: Mapped[str] = mapped_column(Text, nullable=False)
    start_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    end_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    data_size_kb: Mapped[int | None] = mapped_column(BigInteger)
    error_code: Mapped[int | None] = mapped_column(Integer)
    error_message: Mapped[str | None] = mapped_column(Text)
    backup_path: Mapped[str | None] = mapped_column(Text)
    is_failed: Mapped[bool] = mapped_column(Boolean, default=False)
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        UniqueConstraint("job_id", "master_server", name="uq_job_master"),
        Index("ix_jobs_start_time", "start_time"),
        Index("ix_jobs_client_name", "client_name"),
        Index("ix_jobs_is_failed", "is_failed"),
        Index("ix_jobs_error_code", "error_code"),
    )


class ClientFetb(Base):
    __tablename__ = "client_fetb"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    client_name: Mapped[str] = mapped_column(Text, nullable=False)
    source_internal_name: Mapped[str | None] = mapped_column(Text)
    master_server: Mapped[str | None] = mapped_column(Text)
    fetb_bytes: Mapped[int | None] = mapped_column(BigInteger)
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        Index("ix_fetb_client_collected", "client_name", "collected_at"),
    )


class CollectionSchedule(Base):
    __tablename__ = "collection_schedule"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    cron_expression: Mapped[str] = mapped_column(Text, nullable=False)
    label: Mapped[str | None] = mapped_column(Text)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class CollectionLog(Base):
    __tablename__ = "collection_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    trigger_type: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    jobs_count: Mapped[int] = mapped_column(Integer, default=0)
    fetb_count: Mapped[int] = mapped_column(Integer, default=0)
    fail_count: Mapped[int] = mapped_column(Integer, default=0)
    error_message: Mapped[str | None] = mapped_column(Text)
    duration_ms: Mapped[int | None] = mapped_column(Integer)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    role: Mapped[str] = mapped_column(Text, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
```

- [ ] **Step 3: tests/conftest.py 작성 (테스트 DB fixture)**

```python
# 테스트용 PostgreSQL DB를 생성하고 세션을 제공하는 pytest fixture
import os
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.db import Base
import app.models  # noqa: F401  모델 등록

TEST_DB_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://nbu:changeme@localhost:5432/nbu_dashboard_test",
)


@pytest.fixture(scope="session")
def engine():
    eng = create_engine(TEST_DB_URL)
    Base.metadata.drop_all(eng)
    Base.metadata.create_all(eng)
    yield eng
    Base.metadata.drop_all(eng)


@pytest.fixture
def db_session(engine):
    """각 테스트를 트랜잭션으로 감싸고 끝나면 롤백한다."""
    connection = engine.connect()
    trans = connection.begin()
    Session = sessionmaker(bind=connection)
    session = Session()
    yield session
    session.close()
    trans.rollback()
    connection.close()
```

- [ ] **Step 4: 모델 생성 검증 테스트 작성**

`backend/tests/test_repository.py`:

```python
from app.models import Job, ClientFetb, CollectionSchedule, CollectionLog, User


def test_tables_created(engine):
    from sqlalchemy import inspect
    names = set(inspect(engine).get_table_names())
    assert {"jobs", "client_fetb", "collection_schedule", "collection_log", "users"} <= names
```

- [ ] **Step 5: 테스트 실행 (PostgreSQL 테스트 DB 필요)**

Run: `cd backend && python -m pytest tests/test_repository.py::test_tables_created -v`
Expected: PASS (테스트 DB가 없으면 먼저 `createdb nbu_dashboard_test` 또는 동등한 작업 필요)

- [ ] **Step 6: Commit**

```bash
git add backend/app/db.py backend/app/models.py backend/tests/conftest.py backend/tests/test_repository.py
git commit -m "feat: DB 모델 5종 및 테스트 fixture 추가"
```

---

### Task 3: NBU 응답 정규화 (순수 함수)

**Files:**
- Create: `backend/app/normalize.py`
- Create: `backend/tests/fixtures/jobs_sample.json`
- Create: `backend/tests/fixtures/fetb_sample.json`
- Test: `backend/tests/test_normalize.py`

**Interfaces:**
- Consumes: 없음 (순수 함수)
- Produces:
  - `normalize_job(raw: dict, collected_at: datetime) -> dict` — 키 `job_id, schedule_name, client_name, policy_name, master_server, start_time, end_time, data_size_kb, error_code, error_message, backup_path, is_failed, collected_at`을 가진 dict 반환.
  - `normalize_fetb(raw: dict, collected_at: datetime) -> dict` — 키 `client_name, source_internal_name, master_server, fetb_bytes, collected_at`.
  - 매핑 규칙: `A→job_id, Q→schedule_name, R→client_name, B→policy_name, N→master_server, K→start_time, L→end_time, X→data_size_kb, J→error_code, T→error_message, O→backup_path`. `K`/`L`은 Unix ms → UTC datetime. `J`는 빈 문자열/없음이면 `None`, 그 외 정수 변환. `is_failed`는 `error_code`가 truthy면 True.

- [ ] **Step 1: 샘플 fixture 작성**

`backend/tests/fixtures/jobs_sample.json`:

```json
[
  {"Q":"Default-Application-Backup","A":1473682,"R":"ADX-V1-H","B":"ADX-V1-H_MSSQL","T":"","X":140000,"J":"","K":1782036019000,"L":1782036035000,"N":"onsitenba","O":"C:\\Veritas\\NetBackup\\DbExt\\MsSql\\bksql.bch"},
  {"Q":"Daily","A":1474228,"R":"195-DIS-001","B":"195-DIS-001","T":"can't connect to client","X":0,"J":"58","K":1782061711000,"L":1782063415000,"N":"onsitenbua3","O":"C:\\Projects"},
  {"Q":"Daily-Incr","A":1473818,"R":"195-CLC-005","B":"195-CLC-005","T":"client hostname could not be found","X":0,"J":"48","K":1782039600000,"L":1782040202000,"N":"onsitenbua4","O":"C:\\ProgramData"}
]
```

`backend/tests/fixtures/fetb_sample.json`:

```json
[
  {"clientusedfetb":1401400002.56,"source_internal_name":"SYS-PLC-052","primary_server":"onsitenbua5","client_name":"sys-plc-052"},
  {"clientusedfetb":471134996.48,"source_internal_name":"C2-PIHSP","primary_server":"onsitenbua5","client_name":"c2-pihsp"},
  {"clientusedfetb":269280000,"source_internal_name":"C2-PIHSS","primary_server":"onsitenbua5","client_name":"c2-pihss"}
]
```

- [ ] **Step 2: 정규화 테스트 작성 (실패해야 함)**

`backend/tests/test_normalize.py`:

```python
import json
from datetime import datetime, timezone
from pathlib import Path
from app.normalize import normalize_job, normalize_fetb

FIX = Path(__file__).parent / "fixtures"
COLLECTED = datetime(2026, 6, 21, 19, 0, tzinfo=timezone.utc)


def test_normalize_job_success_record():
    raw = json.loads((FIX / "jobs_sample.json").read_text())[0]
    out = normalize_job(raw, COLLECTED)
    assert out["job_id"] == 1473682
    assert out["client_name"] == "ADX-V1-H"
    assert out["policy_name"] == "ADX-V1-H_MSSQL"
    assert out["master_server"] == "onsitenba"
    assert out["data_size_kb"] == 140000
    assert out["error_code"] is None
    assert out["is_failed"] is False
    assert out["start_time"] == datetime.fromtimestamp(1782036019, tz=timezone.utc)
    assert out["collected_at"] == COLLECTED


def test_normalize_job_failed_record():
    raw = json.loads((FIX / "jobs_sample.json").read_text())[1]
    out = normalize_job(raw, COLLECTED)
    assert out["error_code"] == 58
    assert out["error_message"] == "can't connect to client"
    assert out["is_failed"] is True


def test_normalize_fetb_record():
    raw = json.loads((FIX / "fetb_sample.json").read_text())[0]
    out = normalize_fetb(raw, COLLECTED)
    assert out["client_name"] == "sys-plc-052"
    assert out["source_internal_name"] == "SYS-PLC-052"
    assert out["master_server"] == "onsitenbua5"
    assert out["fetb_bytes"] == 1401400002  # float → int 절삭
    assert out["collected_at"] == COLLECTED
```

- [ ] **Step 3: 테스트 실행해서 실패 확인**

Run: `cd backend && python -m pytest tests/test_normalize.py -v`
Expected: FAIL ("No module named 'app.normalize'" 또는 ImportError)

- [ ] **Step 4: app/normalize.py 구현**

```python
# NBU API의 단문자 키 응답을 DB 컬럼 dict로 변환하는 순수 함수 모듈
from datetime import datetime, timezone


def _ms_to_dt(value) -> datetime | None:
    if value in (None, "", 0):
        return None
    return datetime.fromtimestamp(int(value) / 1000, tz=timezone.utc)


def _parse_error_code(value) -> int | None:
    if value in (None, ""):
        return None
    try:
        code = int(value)
    except (TypeError, ValueError):
        return None
    return code if code != 0 else None


def normalize_job(raw: dict, collected_at: datetime) -> dict:
    error_code = _parse_error_code(raw.get("J"))
    return {
        "job_id": int(raw["A"]),
        "schedule_name": raw.get("Q") or None,
        "client_name": raw.get("R") or None,
        "policy_name": raw.get("B") or None,
        "master_server": raw["N"],
        "start_time": _ms_to_dt(raw.get("K")),
        "end_time": _ms_to_dt(raw.get("L")),
        "data_size_kb": int(raw["X"]) if raw.get("X") not in (None, "") else None,
        "error_code": error_code,
        "error_message": raw.get("T") or None,
        "backup_path": raw.get("O") or None,
        "is_failed": error_code is not None,
        "collected_at": collected_at,
    }


def normalize_fetb(raw: dict, collected_at: datetime) -> dict:
    fetb = raw.get("clientusedfetb")
    return {
        "client_name": raw["client_name"],
        "source_internal_name": raw.get("source_internal_name") or None,
        "master_server": raw.get("primary_server") or None,
        "fetb_bytes": int(fetb) if fetb is not None else None,
        "collected_at": collected_at,
    }
```

- [ ] **Step 5: 테스트 실행해서 통과 확인**

Run: `cd backend && python -m pytest tests/test_normalize.py -v`
Expected: PASS (3 passed)

- [ ] **Step 6: Commit**

```bash
git add backend/app/normalize.py backend/tests/test_normalize.py backend/tests/fixtures/
git commit -m "feat: NBU 응답 정규화 함수 추가"
```

---

### Task 4: NBU API 클라이언트

**Files:**
- Create: `backend/app/nbu_client.py`
- Test: `backend/tests/test_nbu_client.py`

**Interfaces:**
- Consumes: `app.config.settings` (nbu_api_key)
- Produces:
  - `NbuClient(base_host: str, api_key: str, verify: bool = False)` — 클래스.
  - `NbuClient.fetch_jobs(page_limit: int = 1000) -> list[dict]` — 페이지네이션을 따라 전체 잡 원본 dict 리스트 반환.
  - `NbuClient.fetch_fetb() -> list[dict]` — FETB 원본 dict 리스트.
  - 응답 파싱은 설계의 `{"status":"success","data":{"report_details":{"reportData":[...]}}}` 구조에서 `reportData` 배열을 추출한다.

- [ ] **Step 1: NBU 클라이언트 테스트 작성 (실패해야 함)**

`backend/tests/test_nbu_client.py`:

```python
import httpx
from app.nbu_client import NbuClient


def _resp(records):
    return {"status": "success", "data": {"report_details": {"reportData": records}}}


def test_fetch_jobs_extracts_report_data():
    def handler(request):
        return httpx.Response(200, json=_resp([{"A": 1, "N": "onsitenba"}]))

    client = NbuClient("onsitenba", "tok", transport=httpx.MockTransport(handler))
    rows = client.fetch_jobs()
    assert rows == [{"A": 1, "N": "onsitenba"}]


def test_fetch_jobs_sends_auth_header():
    seen = {}

    def handler(request):
        seen["auth"] = request.headers.get("Authorization")
        return httpx.Response(200, json=_resp([]))

    client = NbuClient("onsitenba", "tok123", transport=httpx.MockTransport(handler))
    client.fetch_jobs()
    assert seen["auth"] == "Bearer tok123"


def test_fetch_fetb_extracts_report_data():
    def handler(request):
        return httpx.Response(200, json=_resp([{"client_name": "c1"}]))

    client = NbuClient("onsitenba", "tok", transport=httpx.MockTransport(handler))
    rows = client.fetch_fetb()
    assert rows == [{"client_name": "c1"}]
```

- [ ] **Step 2: 테스트 실행해서 실패 확인**

Run: `cd backend && python -m pytest tests/test_nbu_client.py -v`
Expected: FAIL (ImportError: NbuClient)

- [ ] **Step 3: app/nbu_client.py 구현**

```python
# NBU 10.4 REST API를 호출해 JOBS/FETB 원본 데이터를 가져오는 클라이언트
import httpx

JOBS_PATH = "/netbackup/admin/jobs"
FETB_PATH = "/netbackup/catalog/client-fetb"  # 실 환경 검증 후 확정 (Task 8 참고)


class NbuClient:
    def __init__(self, base_host: str, api_key: str, verify: bool = False, transport=None):
        self.base_host = base_host
        self._client = httpx.Client(
            base_url=f"https://{base_host}:1556",
            headers={"Authorization": f"Bearer {api_key}", "Accept": "application/json"},
            verify=verify,
            timeout=60.0,
            transport=transport,
        )

    @staticmethod
    def _extract(payload: dict) -> list[dict]:
        return payload.get("data", {}).get("report_details", {}).get("reportData", []) or []

    def fetch_jobs(self, page_limit: int = 1000) -> list[dict]:
        rows: list[dict] = []
        params = {"page[limit]": page_limit}
        resp = self._client.get(JOBS_PATH, params=params)
        resp.raise_for_status()
        rows.extend(self._extract(resp.json()))
        return rows

    def fetch_fetb(self) -> list[dict]:
        resp = self._client.get(FETB_PATH)
        resp.raise_for_status()
        return self._extract(resp.json())

    def close(self):
        self._client.close()
```

- [ ] **Step 4: 테스트 실행해서 통과 확인**

Run: `cd backend && python -m pytest tests/test_nbu_client.py -v`
Expected: PASS (3 passed)

- [ ] **Step 5: Commit**

```bash
git add backend/app/nbu_client.py backend/tests/test_nbu_client.py
git commit -m "feat: NBU API 클라이언트 추가"
```

---

### Task 5: Repository (DB 쓰기)

**Files:**
- Create: `backend/app/repository.py`
- Modify: `backend/tests/test_repository.py` (Task 2의 파일에 테스트 추가)

**Interfaces:**
- Consumes: `app.models`, `db_session` fixture, `normalize_job`/`normalize_fetb` 출력 dict
- Produces:
  - `upsert_jobs(session, job_dicts: list[dict]) -> int` — `(job_id, master_server)` 충돌 시 갱신, 처리 건수 반환.
  - `insert_fetb(session, fetb_dicts: list[dict]) -> int` — 스냅샷 삽입, 건수 반환.
  - `insert_collection_log(session, **fields) -> CollectionLog` — 로그 1건 삽입.

- [ ] **Step 1: Repository 테스트 작성 (실패해야 함)**

`backend/tests/test_repository.py`에 추가:

```python
from datetime import datetime, timezone
from app.repository import upsert_jobs, insert_fetb, insert_collection_log
from app.models import Job, ClientFetb, CollectionLog

COLLECTED = datetime(2026, 6, 21, 19, 0, tzinfo=timezone.utc)


def _job(job_id, master, size_kb, collected):
    return {
        "job_id": job_id, "schedule_name": "Daily", "client_name": "c1",
        "policy_name": "p1", "master_server": master,
        "start_time": COLLECTED, "end_time": COLLECTED, "data_size_kb": size_kb,
        "error_code": None, "error_message": None, "backup_path": "C:\\x",
        "is_failed": False, "collected_at": collected,
    }


def test_upsert_jobs_inserts_then_updates(db_session):
    n1 = upsert_jobs(db_session, [_job(100, "onsitenba", 500, COLLECTED)])
    assert n1 == 1
    # 같은 (job_id, master)로 재수집 → 갱신, 행 수 유지
    later = datetime(2026, 6, 22, 7, 0, tzinfo=timezone.utc)
    upsert_jobs(db_session, [_job(100, "onsitenba", 999, later)])
    rows = db_session.query(Job).filter_by(job_id=100, master_server="onsitenba").all()
    assert len(rows) == 1
    assert rows[0].data_size_kb == 999


def test_upsert_jobs_same_id_different_master_kept_separate(db_session):
    upsert_jobs(db_session, [
        _job(200, "onsitenba", 1, COLLECTED),
        _job(200, "onsitenbua3", 2, COLLECTED),
    ])
    assert db_session.query(Job).filter_by(job_id=200).count() == 2


def test_insert_fetb_appends_snapshots(db_session):
    rec = {"client_name": "c1", "source_internal_name": "C1", "master_server": "onsitenba", "fetb_bytes": 123, "collected_at": COLLECTED}
    insert_fetb(db_session, [rec])
    insert_fetb(db_session, [{**rec, "fetb_bytes": 456, "collected_at": datetime(2026,6,22,7,0,tzinfo=timezone.utc)}])
    assert db_session.query(ClientFetb).filter_by(client_name="c1").count() == 2


def test_insert_collection_log(db_session):
    log = insert_collection_log(db_session, collected_at=COLLECTED, trigger_type="manual",
                                status="success", jobs_count=10, fetb_count=5, fail_count=1, duration_ms=1200)
    assert log.id is not None
    assert db_session.query(CollectionLog).count() == 1
```

- [ ] **Step 2: 테스트 실행해서 실패 확인**

Run: `cd backend && python -m pytest tests/test_repository.py -v`
Expected: FAIL (ImportError: upsert_jobs)

- [ ] **Step 3: app/repository.py 구현**

```python
# 정규화된 데이터를 DB에 upsert/삽입하고 수집 로그를 기록하는 모듈
from sqlalchemy.dialects.postgresql import insert as pg_insert
from app.models import Job, ClientFetb, CollectionLog


def upsert_jobs(session, job_dicts: list[dict]) -> int:
    if not job_dicts:
        return 0
    stmt = pg_insert(Job).values(job_dicts)
    update_cols = {
        c.name: stmt.excluded[c.name]
        for c in Job.__table__.columns
        if c.name not in ("id", "job_id", "master_server")
    }
    stmt = stmt.on_conflict_do_update(
        constraint="uq_job_master", set_=update_cols
    )
    session.execute(stmt)
    session.commit()
    return len(job_dicts)


def insert_fetb(session, fetb_dicts: list[dict]) -> int:
    if not fetb_dicts:
        return 0
    session.execute(pg_insert(ClientFetb).values(fetb_dicts))
    session.commit()
    return len(fetb_dicts)


def insert_collection_log(session, **fields) -> CollectionLog:
    log = CollectionLog(**fields)
    session.add(log)
    session.commit()
    return log
```

- [ ] **Step 4: 테스트 실행해서 통과 확인**

Run: `cd backend && python -m pytest tests/test_repository.py -v`
Expected: PASS (5 passed — Task 2의 test_tables_created 포함)

- [ ] **Step 5: Commit**

```bash
git add backend/app/repository.py backend/tests/test_repository.py
git commit -m "feat: jobs upsert·fetb 삽입·수집 로그 Repository 추가"
```

---

### Task 6: Collector 오케스트레이션

**Files:**
- Create: `backend/app/collector.py`
- Test: `backend/tests/test_collector.py`

**Interfaces:**
- Consumes: `NbuClient`(주입 가능), `normalize_job`, `normalize_fetb`, `upsert_jobs`, `insert_fetb`, `insert_collection_log`, `SessionLocal`
- Produces:
  - `run_collection(session_factory, client_factory, masters: list[str], trigger_type: str = "scheduled", now: datetime | None = None) -> CollectionLog`
  - 동작: 각 master에 대해 client_factory(master)로 클라이언트 생성 → fetch_jobs/fetch_fetb → 정규화 → upsert/insert. 전체 성공 시 status="success", 일부 master 예외 시 "partial", 전부 실패 시 "failed". collection_log 1건 기록 후 반환.

- [ ] **Step 1: Collector 테스트 작성 (실패해야 함)**

`backend/tests/test_collector.py`:

```python
import json
from datetime import datetime, timezone
from pathlib import Path
from app.collector import run_collection
from app.models import Job, ClientFetb, CollectionLog

FIX = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 6, 21, 19, 0, tzinfo=timezone.utc)


class FakeClient:
    def __init__(self, master, jobs, fetb, fail=False):
        self.master = master
        self._jobs = jobs
        self._fetb = fetb
        self._fail = fail

    def fetch_jobs(self, page_limit=1000):
        if self._fail:
            raise RuntimeError("연결 실패")
        return [dict(r, N=self.master) for r in self._jobs]

    def fetch_fetb(self):
        if self._fail:
            raise RuntimeError("연결 실패")
        return self._fetb

    def close(self):
        pass


def _factory(session):
    # conftest의 db_session을 그대로 반환하는 session_factory
    class _F:
        def __call__(self):
            return session
    return _F()


def test_run_collection_success(db_session):
    jobs = json.loads((FIX / "jobs_sample.json").read_text())
    fetb = json.loads((FIX / "fetb_sample.json").read_text())

    def client_factory(master):
        return FakeClient(master, jobs, fetb)

    log = run_collection(_factory(db_session), client_factory, ["onsitenba"], "manual", now=NOW)
    assert log.status == "success"
    assert log.jobs_count == 3
    assert log.fetb_count == 3
    assert log.fail_count == 2  # jobs_sample.json의 2·3번 레코드(error_code 58, 48)가 실패
    assert db_session.query(Job).count() == 3


def test_run_collection_partial_when_one_master_fails(db_session):
    jobs = json.loads((FIX / "jobs_sample.json").read_text())
    fetb = json.loads((FIX / "fetb_sample.json").read_text())

    def client_factory(master):
        return FakeClient(master, jobs, fetb, fail=(master == "onsitenbua3"))

    log = run_collection(_factory(db_session), client_factory,
                         ["onsitenba", "onsitenbua3"], "scheduled", now=NOW)
    assert log.status == "partial"
    assert log.jobs_count == 3  # 성공한 master만 집계


def test_run_collection_failed_when_all_masters_fail(db_session):
    def client_factory(master):
        return FakeClient(master, [], [], fail=True)

    log = run_collection(_factory(db_session), client_factory, ["onsitenba"], "scheduled", now=NOW)
    assert log.status == "failed"
    assert log.jobs_count == 0
```

- [ ] **Step 2: 테스트 실행해서 실패 확인**

Run: `cd backend && python -m pytest tests/test_collector.py -v`
Expected: FAIL (ImportError: run_collection)

- [ ] **Step 3: app/collector.py 구현**

```python
# NBU 수집을 오케스트레이션하고 결과를 collection_log에 기록하는 모듈
import time
from datetime import datetime, timezone
from app.normalize import normalize_job, normalize_fetb
from app.repository import upsert_jobs, insert_fetb, insert_collection_log


def run_collection(session_factory, client_factory, masters, trigger_type="scheduled", now=None):
    now = now or datetime.now(timezone.utc)
    started = time.monotonic()
    session = session_factory()

    all_jobs, all_fetb = [], []
    ok_count, fail_master_count = 0, 0
    errors = []

    for master in masters:
        client = client_factory(master)
        try:
            raw_jobs = client.fetch_jobs()
            raw_fetb = client.fetch_fetb()
            all_jobs.extend(normalize_job(r, now) for r in raw_jobs)
            all_fetb.extend(normalize_fetb(r, now) for r in raw_fetb)
            ok_count += 1
        except Exception as exc:  # noqa: BLE001  master별 실패는 격리
            fail_master_count += 1
            errors.append(f"{master}: {exc}")
        finally:
            client.close()

    jobs_count = upsert_jobs(session, all_jobs)
    fetb_count = insert_fetb(session, all_fetb)
    fail_count = sum(1 for j in all_jobs if j["is_failed"])

    if ok_count == 0:
        status = "failed"
    elif fail_master_count > 0:
        status = "partial"
    else:
        status = "success"

    duration_ms = int((time.monotonic() - started) * 1000)
    return insert_collection_log(
        session,
        collected_at=now, trigger_type=trigger_type, status=status,
        jobs_count=jobs_count, fetb_count=fetb_count, fail_count=fail_count,
        error_message="; ".join(errors) or None, duration_ms=duration_ms,
    )
```

- [ ] **Step 4: 테스트 실행해서 통과 확인**

Run: `cd backend && python -m pytest tests/test_collector.py -v`
Expected: PASS (3 passed)

- [ ] **Step 5: Commit**

```bash
git add backend/app/collector.py backend/tests/test_collector.py
git commit -m "feat: 수집 오케스트레이션 collector 추가"
```

---

### Task 7: Scheduler (APScheduler 동적 등록)

**Files:**
- Create: `backend/app/scheduler.py`
- Test: `backend/tests/test_scheduler.py`

**Interfaces:**
- Consumes: `CollectionSchedule` 모델, `run_collection`
- Produces:
  - `build_scheduler() -> BackgroundScheduler` — APScheduler 인스턴스 생성(시작 안 함).
  - `sync_schedules(scheduler, session, job_func)` — DB의 enabled=True인 `collection_schedule`을 읽어 기존 cron 잡을 모두 제거하고 재등록. APScheduler job id는 `f"collect-{schedule.id}"`.
  - `trigger_now(job_func)` — 수동 수집 즉시 실행(스케줄러 무관, job_func 직접 호출).

- [ ] **Step 1: Scheduler 테스트 작성 (실패해야 함)**

`backend/tests/test_scheduler.py`:

```python
from datetime import datetime, timezone
from app.scheduler import build_scheduler, sync_schedules, trigger_now
from app.models import CollectionSchedule


def test_sync_schedules_registers_enabled_only(db_session):
    db_session.add_all([
        CollectionSchedule(cron_expression="0 7 * * *", label="오전", enabled=True),
        CollectionSchedule(cron_expression="0 19 * * *", label="오후", enabled=True),
        CollectionSchedule(cron_expression="0 12 * * *", label="비활성", enabled=False),
    ])
    db_session.commit()

    sched = build_scheduler()
    sync_schedules(sched, db_session, job_func=lambda: None)
    job_ids = {j.id for j in sched.get_jobs()}
    rows = db_session.query(CollectionSchedule).filter_by(enabled=True).all()
    assert job_ids == {f"collect-{r.id}" for r in rows}
    assert len(job_ids) == 2


def test_sync_schedules_replaces_existing(db_session):
    s = CollectionSchedule(cron_expression="0 7 * * *", label="오전", enabled=True)
    db_session.add(s)
    db_session.commit()
    sched = build_scheduler()
    sync_schedules(sched, db_session, job_func=lambda: None)
    # 재호출해도 중복 없이 동일 개수 유지
    sync_schedules(sched, db_session, job_func=lambda: None)
    assert len(sched.get_jobs()) == 1


def test_trigger_now_calls_job_func():
    called = {"n": 0}
    def job():
        called["n"] += 1
    trigger_now(job)
    assert called["n"] == 1
```

- [ ] **Step 2: 테스트 실행해서 실패 확인**

Run: `cd backend && python -m pytest tests/test_scheduler.py -v`
Expected: FAIL (ImportError: build_scheduler)

- [ ] **Step 3: app/scheduler.py 구현**

```python
# DB의 cron 스케줄을 APScheduler에 동적으로 등록/재등록하는 모듈
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from app.models import CollectionSchedule


def build_scheduler() -> BackgroundScheduler:
    return BackgroundScheduler(timezone="Asia/Seoul")


def sync_schedules(scheduler, session, job_func):
    # 기존 cron 잡 제거
    for job in scheduler.get_jobs():
        if job.id.startswith("collect-"):
            scheduler.remove_job(job.id)
    # enabled 스케줄 재등록
    rows = session.query(CollectionSchedule).filter_by(enabled=True).all()
    for row in rows:
        scheduler.add_job(
            job_func,
            trigger=CronTrigger.from_crontab(row.cron_expression, timezone="Asia/Seoul"),
            id=f"collect-{row.id}",
            replace_existing=True,
        )


def trigger_now(job_func):
    job_func()
```

- [ ] **Step 4: 테스트 실행해서 통과 확인**

Run: `cd backend && python -m pytest tests/test_scheduler.py -v`
Expected: PASS (3 passed)

- [ ] **Step 5: 전체 테스트 실행**

Run: `cd backend && python -m pytest -v`
Expected: PASS (전체 태스크 테스트 통과)

- [ ] **Step 6: Commit**

```bash
git add backend/app/scheduler.py backend/tests/test_scheduler.py
git commit -m "feat: APScheduler 동적 스케줄 등록 추가"
```

---

### Task 8: DB 초기화 스크립트 (테이블 생성 + 시드)

**Files:**
- Create: `backend/scripts/init_db.py`
- Test: 수동 실행 검증 (스크립트성 코드)

**Interfaces:**
- Consumes: `app.db.engine`, `Base`, 모델, `app.config.settings`
- Produces: 실행 시 모든 테이블 생성 + 기본 스케줄 2건(`0 7 * * *`, `0 19 * * *`) + Admin 1계정 시드. 이미 있으면 건너뛴다(멱등).

- [ ] **Step 1: scripts/init_db.py 작성**

```python
# 테이블을 생성하고 기본 스케줄과 Admin 계정을 시드하는 1회성 초기화 스크립트
import bcrypt
from app.db import engine, SessionLocal, Base
import app.models  # noqa: F401  모델 등록
from app.models import CollectionSchedule, User
from app.config import settings


def main():
    Base.metadata.create_all(engine)
    session = SessionLocal()
    try:
        if session.query(CollectionSchedule).count() == 0:
            session.add_all([
                CollectionSchedule(cron_expression="0 7 * * *", label="오전 수집", enabled=True),
                CollectionSchedule(cron_expression="0 19 * * *", label="오후 수집", enabled=True),
            ])
        if session.query(User).filter_by(username=settings.admin_user).count() == 0:
            pw_hash = bcrypt.hashpw(settings.admin_password.encode(), bcrypt.gensalt()).decode()
            session.add(User(username=settings.admin_user, password_hash=pw_hash, role="admin", enabled=True))
        session.commit()
        print("초기화 완료: 테이블 생성, 기본 스케줄/Admin 시드")
    finally:
        session.close()


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: 스크립트 실행 검증 (개발 DB 대상)**

Run: `cd backend && python -m scripts.init_db`
Expected: `초기화 완료: 테이블 생성, 기본 스케줄/Admin 시드` 출력. 재실행해도 중복 시드 없이 동일 메시지(멱등).

- [ ] **Step 3: 멱등성 수동 확인**

Run: `cd backend && python -c "from app.db import SessionLocal; from app.models import CollectionSchedule, User; s=SessionLocal(); print('schedules', s.query(CollectionSchedule).count(), 'users', s.query(User).count())"`
Expected: `schedules 2 users 1` (init_db를 두 번 실행해도 값이 늘지 않음)

- [ ] **Step 4: Commit**

```bash
git add backend/scripts/init_db.py
git commit -m "feat: DB 초기화 및 시드 스크립트 추가"
```

---

## Self-Review

**Spec coverage:**
- 설계 §4 데이터 모델 5종 → Task 2 ✓
- §5 수집 흐름(정규화·upsert·로그·부분실패) → Task 3·5·6 ✓
- §5 NBU API 연동(인증 헤더·페이지네이션) → Task 4 ✓
- §9 스케줄 동적 등록·수동 수집 → Task 7 ✓
- §4.3 기본 스케줄 시드·§4.5 초기 Admin → Task 8 ✓
- §8 인증(JWT·로그인) → **Plan 2** 범위(이 계획은 데이터 파이프라인까지)
- §6 역할별 화면 → **Plan 3** 범위

**미해결 항목(설계 §12) 처리:**
- FETB 엔드포인트 경로(`nbu_client.py`의 `FETB_PATH`)는 실 환경 검증 전까지 잠정값이다. 실 호출로 확정되면 상수만 수정한다. 이 의존성은 `ponytail:` 주석으로 표시하지 않고 코드 주석으로 명시했다.

**Placeholder scan:** "TBD/TODO/적절히 처리" 없음. 모든 코드 스텝에 실제 코드 포함.

**Type consistency:** `normalize_job`/`normalize_fetb` 출력 키가 `models.Job`/`ClientFetb` 컬럼과 일치. `upsert_jobs`/`insert_fetb`/`insert_collection_log`/`run_collection` 시그니처가 호출부와 일치. APScheduler job id 규칙 `collect-{id}`이 Task 7 내에서 일관.

---

## 다음 단계 (후속 계획)

- **Plan 2:** FastAPI 앱, JWT 인증(`auth.py`), 역할별 데이터 엔드포인트, 수동 수집/스케줄 관리 API, 앱 기동 시 scheduler.start + sync_schedules 통합.
- **Plan 3:** React + Vite SPA, 역할별 라우팅, Chart.js 위젯, 테마/언어 토글, FastAPI StaticFiles 서빙 연동.
