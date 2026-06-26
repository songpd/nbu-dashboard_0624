# NetBackup 모니터링 대시보드 — 설계 문서

- **작성일.** 2026-06-26
- **상태.** 설계 확정 (구현 계획 수립 전)
- **대상 환경.** 폐쇄망 Windows VM (Gen8 호스팅 장비)

---

## 1. 목표

폐쇄망에서 운영되는 NetBackup 10.4 서버(약 600 클라이언트, 1일 1,000여 잡)의 백업 데이터를 하루 2회 REST API로 수집해 DB에 누적하고, 역할별로 차별화된 전문 대시보드로 추이까지 직관적으로 보여준다.

### 성공 기준

- 07:00 / 19:00 자동 수집이 JOBS · FETB · FAIL 3종 데이터를 빠짐없이 DB에 누적한다.
- 동일 잡이 재수집돼도 중복 없이 upsert된다.
- Admin · IT Staff · Management 3개 역할이 각자 다른 화면을 본다.
- 수집 스케줄을 UI에서 추가/수정/삭제하면 재시작 없이 즉시 반영된다.
- EN/KO 언어 전환과 Light/Dark 모드를 모든 화면에서 지원한다.

---

## 2. 기술 스택

| 영역 | 선택 | 근거 |
|------|------|------|
| 백엔드 | Python 3.11+ / FastAPI | 폐쇄망에서 Python 기반 운영이 익숙하고, 비동기 API·JWT·스케줄러 통합이 깔끔하다. |
| DB | PostgreSQL 15+ | 연 36만 건 이상 누적과 복잡한 추이 집계에 안정적이다. |
| 스케줄러 | APScheduler | FastAPI 프로세스에 내장, cron 표현식 동적 등록/해제가 가능하다. |
| 프론트엔드 | React 18 + Vite | 정적 빌드 산출물을 FastAPI가 서빙, 폐쇄망 배포가 단순하다. |
| 차트 | Chart.js 4 | 의존성이 가볍고 오프라인 번들이 쉽다. |
| 인증 | JWT (만료 8시간) | 역할 기반 접근 제어. |

### 폐쇄망 배포 전제

- 모든 npm/pip 패키지는 인터넷 연결된 환경에서 사전 번들 후 VM에 반입한다.
- 프론트엔드는 `vite build` 정적 산출물을 FastAPI `StaticFiles`로 서빙한다(단일 서버, 단일 포트).
- 폰트(Pretendard / IBM Plex Mono)는 로컬 폰트 파일로 동봉한다. 한글 인터페이스이므로 한글 글리프를 포함한 Pretendard를 본문·제목에 사용한다.

---

## 3. 아키텍처

```
┌──────────────────────────────────────────────────────────────┐
│                   Windows VM (폐쇄망)                          │
│                                                                │
│  ┌──────────────┐   API 호출   ┌────────────────────────────┐ │
│  │  NBU 10.4    │ ◄─────────── │  Collector (APScheduler)   │ │
│  │  REST API    │              │  07:00 / 19:00 + 수동 실행 │ │
│  │  :1556       │ ──JSON────►  │  JOBS · FETB · FAIL 3종     │ │
│  └──────────────┘              └─────────────┬──────────────┘ │
│                                              │ upsert          │
│                                   ┌──────────▼──────────┐      │
│                                   │   PostgreSQL        │      │
│                                   │   (누적 DB)         │      │
│                                   └──────────┬──────────┘      │
│                                              │ 조회            │
│                                   ┌──────────▼──────────┐      │
│                                   │   FastAPI Backend   │      │
│                                   │   REST API + JWT    │      │
│                                   │   StaticFiles 서빙  │      │
│                                   └──────────┬──────────┘      │
│                                              │                 │
│                                   ┌──────────▼──────────┐      │
│                                   │  React (Vite build) │      │
│                                   │  역할별 뷰 3종       │      │
│                                   └─────────────────────┘      │
└──────────────────────────────────────────────────────────────┘
                         ▲ 브라우저 (내부망)
```

### 모듈 경계

| 모듈 | 책임 | 의존 |
|------|------|------|
| `collector` | NBU API 호출, 응답 정규화, DB upsert, 수집 로그 기록 | DB, NBU API |
| `scheduler` | cron 스케줄을 DB에서 읽어 APScheduler에 등록, 수동 트리거 | collector, DB |
| `api` | REST 엔드포인트, 역할별 데이터 필터링, 집계 쿼리 | DB |
| `auth` | JWT 발급/검증, 역할 확인 | DB |
| `web` | React SPA, 역할별 라우팅, 차트 렌더링, 테마/언어 | api |

각 모듈은 독립적으로 테스트 가능해야 하며, collector는 NBU API를 mock 응답으로 대체해 단위 테스트한다.

---

## 4. 데이터 모델

> 필드명은 실제 수집 샘플(`sample_data.html`, 2026-06-21 수집분)을 기준으로 확정했다.
> 원본 API는 단문자 키(`A`, `Q`, `R` 등)를 사용하며, collector가 의미 있는 컬럼으로 매핑한다.

### 4.1 jobs (JOBS + FAIL 통합)

| 원본 키 | 컬럼 | 타입 | 설명 |
|---------|------|------|------|
| `A` | `job_id` | BIGINT | 잡 ID (PK 후보, upsert 키) |
| `Q` | `schedule_name` | TEXT | 스케줄 유형 (Daily, Daily-Incr, Weekly 등) |
| `R` | `client_name` | TEXT | 클라이언트 명 |
| `B` | `policy_name` | TEXT | 정책 명 |
| `N` | `master_server` | TEXT | 마스터 서버 (onsitenba 등 4대) |
| `K` | `start_time` | TIMESTAMPTZ | 시작 시각 (원본 Unix ms → 변환) |
| `L` | `end_time` | TIMESTAMPTZ | 종료 시각 (원본 Unix ms → 변환) |
| `X` | `data_size_kb` | BIGINT | 백업 데이터 크기 (KB) |
| `J` | `error_code` | INTEGER | 에러 코드 (성공 시 0/NULL) |
| `T` | `error_message` | TEXT | 에러 메시지 |
| `O` | `backup_path` | TEXT | 백업 경로 |
| — | `is_failed` | BOOLEAN | 실패 여부 (error_code 유무로 파생) |
| — | `collected_at` | TIMESTAMPTZ | 수집 시각 |

- **upsert 키.** `(job_id, master_server)` 복합 유니크. 동일 잡 재수집 시 갱신.
- **인덱스.** `start_time`, `client_name`, `is_failed`, `error_code`.
- **파생 컬럼.** `elapsed_seconds`는 조회 시 `end_time - start_time`으로 계산(저장 안 함).

### 4.2 client_fetb

| 원본 키 | 컬럼 | 타입 | 설명 |
|---------|------|------|------|
| `client_name` | `client_name` | TEXT | 클라이언트 명 |
| `source_internal_name` | `source_internal_name` | TEXT | 내부 소스 명 |
| `primary_server` | `master_server` | TEXT | 마스터 서버 |
| `clientusedfetb` | `fetb_bytes` | BIGINT | FETB 사용량 (bytes) |
| — | `collected_at` | TIMESTAMPTZ | 수집 시각 |

- **누적 방식.** 수집 회차마다 새 행 삽입(스냅샷). `(client_name, collected_at)`으로 추이 조회.

### 4.3 collection_schedule

| 컬럼 | 타입 | 설명 |
|------|------|------|
| `id` | SERIAL PK | |
| `cron_expression` | TEXT | 예: `0 7 * * *` |
| `label` | TEXT | 예: 오전 수집 |
| `enabled` | BOOLEAN | 활성화 여부 |
| `created_at` / `updated_at` | TIMESTAMPTZ | |

- **기본 시드.** `0 7 * * *` (오전), `0 19 * * *` (오후) 2건을 초기 삽입.
- 변경 시 scheduler가 APScheduler 잡을 재등록한다.

### 4.4 collection_log

| 컬럼 | 타입 | 설명 |
|------|------|------|
| `id` | SERIAL PK | |
| `collected_at` | TIMESTAMPTZ | 수집 시각 |
| `trigger_type` | TEXT | scheduled / manual |
| `status` | TEXT | success / partial / failed |
| `jobs_count` / `fetb_count` / `fail_count` | INTEGER | 데이터셋별 수집 건수 |
| `error_message` | TEXT | 실패 시 사유 |
| `duration_ms` | INTEGER | 수집 소요 시간 |

### 4.5 users

| 컬럼 | 타입 | 설명 |
|------|------|------|
| `id` | SERIAL PK | |
| `username` | TEXT UNIQUE | |
| `password_hash` | TEXT | bcrypt |
| `role` | TEXT | admin / it_staff / management |
| `enabled` | BOOLEAN | |
| `created_at` | TIMESTAMPTZ | |

- **초기 Admin.** 설치 시 환경변수(`ADMIN_USER`, `ADMIN_PASSWORD`)로 1계정 생성.

---

## 5. 데이터 수집 흐름

```
1. APScheduler가 cron 시각 도달 → collector.run(trigger="scheduled")
2. collector가 NBU API 3개 엔드포인트 순차 호출
   - JOBS (전체 잡), FETB (클라이언트 사용량), FAIL (실패 잡)
3. 응답 JSON을 정규화 (단문자 키 → 컬럼, Unix ms → TIMESTAMPTZ)
4. jobs는 (job_id, master_server) upsert / client_fetb는 스냅샷 삽입
5. collection_log에 결과 기록 (성공 건수, 소요 시간)
6. 부분 실패 시 status=partial로 기록하고 수집 가능한 데이터는 저장
```

### 검증 기준

- 수집 후 `collection_log.jobs_count`가 API 응답 건수와 일치해야 한다.
- API 호출 실패 시 예외를 잡아 `status=failed`로 기록하고, 이전 데이터는 보존한다.
- 수동 수집(`trigger=manual`)도 동일 경로를 탄다.

### NBU API 연동 참고

- Base URL. `https://{master}:1556/netbackup/admin/jobs`
- 인증. NBU API Key 토큰 (환경변수 보관).
- 페이지네이션. `page[limit]` 파라미터로 대량 잡 분할 수신.
- 마스터 서버 4대(onsitenba, onsitenbua3, onsitenbua4, onsitenbua5)를 순회 수집.

---

## 6. 역할별 화면 구성

### 6.1 Admin — 전체 접근

| 화면 | 주요 내용 |
|------|-----------|
| Overview | KPI 5종, 서버·스케줄별 잡 분포, 스케줄 도넛, 서버별 데이터량, 실패 잡 테이블, FETB Top 10 |
| Jobs | 잡 목록 (필터/검색), 에러코드 필터, 상세 |
| Clients | 클라이언트 상태, 마지막 백업 시각, OS 분류, FETB 순위 |
| Policies | 정책 목록(496종), 연결 클라이언트 수 |
| Storage | 서버별 데이터량/사용률 |
| Alerts | 전체 알람, 확인(ACK) 처리 |
| Trends | 일/주/월별 성공률·데이터량 추이 |
| Settings | 수집 스케줄 관리, 사용자 관리 |

### 6.2 IT Staff — 요약 + 핵심 상세

Overview / Jobs(읽기 전용) / Clients / Alerts(읽기 전용) / Trends. 설정·사용자 관리 접근 불가.

### 6.3 Management — KPI 요약

| 화면 | 주요 내용 |
|------|-----------|
| Overview | 대형 KPI(성공률·클라이언트·FETB), 월별 SLA 달성률 |
| Trends | 30일 성공률 추이, 월별 FETB 누적 |
| SLA Report | 목표(95%) 대비 실적, 기간별 출력 |

---

## 7. 디자인 시스템

> 1차 시안 확정. SBL 가이드라인(`SBL_brand-guidelines_SKILL.md`) 기반.
> claude.ai/design 프로젝트 "NBU Dashboard Design System"에 동기화 완료.

### 7.1 컬러 토큰

| 토큰 | Hex | 용도 |
|------|-----|------|
| Dark | `#141413` | 본문 텍스트, 다크모드 배경 |
| Light | `#FAF9F5` | 라이트모드 배경 |
| Mid Gray | `#B0AEA5` | 보조 텍스트, 테두리 |
| Light Gray | `#E8E6DC` | 미묘한 배경, 구분선 |
| Orange | `#D97757` | 실패·경고·CTA (status: danger) |
| Blue | `#6A9BCC` | 정보·링크·차트 기본 (status: info) |
| Green | `#788C5D` | 성공 상태 (status: success) |

- 한 화면에 accent 색은 2개까지만 강조 사용.
- 텍스트 대비비 4.5:1 이상 유지.

### 7.2 타이포그래피

> SBL 가이드의 Poppins/Lora/IBM Plex Mono는 한글 글리프가 없어 한국어가 시스템 폴백으로 깨진다.
> 한글 인터페이스에 맞춰 본문·제목을 **Pretendard**(한글+라틴 통합, OFL 라이선스)로 교체했다.

| 역할 | 폰트 | 대체 | 비고 |
|------|------|------|------|
| 제목 | Pretendard (600/700) | Malgun Gothic | 한글+라틴 통합 sans |
| 본문 | Pretendard (400) | Malgun Gothic | 한글 serif 가독성 문제로 sans 통일 |
| 데이터/코드 | IBM Plex Mono | Courier New | job_id·서버명 등 숫자·영문 전용 |

- 폰트는 2종(Pretendard + IBM Plex Mono)으로 SBL "한 문서 2개 이하" 규칙을 만족한다.
- 폴백 체인은 `Pretendard → Malgun Gothic → -apple-system → sans-serif`. 폐쇄망 Windows는 Malgun Gothic(맑은 고딕)이 기본 탑재되어 안전한 폴백이다.

### 7.3 테마·언어

- Light/Dark 모드. CSS 변수 `[data-theme]` 토글, localStorage 저장.
- EN/KO 전환. `[data-ko]`/`[data-en]` 요소 표시 제어, localStorage 저장.
- Chart.js 색상도 테마 전환에 연동.

### 7.4 시안 산출물

| 파일 | 내용 |
|------|------|
| `design/tokens/index.html` | 컬러·타이포·radius·surface 토큰 |
| `design/mockup-dashboard.html` | Admin Overview 전체 시안 (실데이터·Chart.js) |
| `design/pages/overview-admin.html` | Admin 초기 시안 |
| `design/pages/overview-management.html` | Management KPI 시안 |
| `design/components/schedule-config.html` | 수집 스케줄 관리 컴포넌트 |

---

## 8. 인증·권한

- 로그인 시 JWT 발급(만료 8시간), 이후 요청에 Bearer 토큰.
- API 엔드포인트별 역할 검증. Management는 상세 잡/설정 접근 차단.
- 초기 Admin은 환경변수로 시드, 이후 Admin이 UI에서 사용자 추가.
- 비밀번호는 bcrypt 해시 저장.

---

## 9. 수집 스케줄 관리 (Admin 전용)

- cron 표현식 기반 스케줄을 UI에서 추가/수정/삭제/토글.
- 변경 시 APScheduler 잡을 동적 재등록(서버 재시작 불필요).
- 기본값 07:00 / 19:00, 사용자가 변경 가능.
- 수동 수집 버튼 제공(즉시 실행).
- 최근 수집 이력(collection_log) 표시.

---

## 10. 실제 환경 기준값 (샘플 2026-06-21 수집)

| 항목 | 값 |
|------|-----|
| 총 잡 수 | 1,094건/회 |
| 실패 잡 | 36건 (성공률 96.7%) |
| 클라이언트 | 530 (FETB), 494 (잡 기준) |
| 정책 수 | 496종 |
| 마스터 서버 | 4대 (onsitenba, onsitenbua3/4/5) |
| 총 백업 데이터 | 약 17.3 TB |
| 총 FETB | 97.6 GB |
| 주요 에러코드 | 58(21건) · 24(5건) · 48(3건) · 9132(3건) |
| 잡 소요시간 | 중앙값 6분, 1,094건 중 1,017건이 30분 이내 |

---

## 11. 범위 밖 (YAGNI)

- 잡 재실행/취소 등 NBU 제어 기능(읽기 전용 대시보드에 집중).
- 멀티 테넌시·외부 SSO 연동.
- 실시간 스트리밍(하루 2회 배치 수집으로 충분).
- 모바일 전용 레이아웃(데스크톱 우선, 반응형은 후속).

---

## 12. 미해결 항목 (구현 계획 단계에서 확정)

- NBU REST API의 FETB·FAIL 엔드포인트 정확한 경로와 응답 스키마(실 환경 1회 호출로 검증 필요).
- API Key 인증 방식 세부(토큰 갱신 주기).
- 스토리지 유닛 용량 API 사용 가능 여부(현재 샘플에 미포함).
