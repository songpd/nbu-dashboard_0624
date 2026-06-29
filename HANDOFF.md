# 작업 핸드오프 — NBU 대시보드

> 마지막 업데이트. 2026-06-29
> 다음 세션은 이 문서부터 읽고 "다음 액션"으로 바로 진행한다.

## 한 줄 요약

폐쇄망 NetBackup 10.4 모니터링 대시보드 프로젝트. **설계 + 디자인 시안 + 백엔드 구현 계획(Plan 1/3)까지 완료**. 구현 착수 직전 **PostgreSQL 미설치로 BLOCKED**, 진행 방식 2개 질문에 사용자 답변 대기 중.

## 현재 위치 (전체 흐름에서)

```
[브레인스토밍] → [설계 문서] → [디자인 시안] → [구현 계획 Plan1] → ★여기서 멈춤★ → [구현 실행] → [Plan2 API] → [Plan3 React]
```

브레인스토밍·설계·시안·Plan 1 계획 작성까지 끝. **Plan 1 구현 실행을 시작하려는 순간 환경 문제로 중단.**

## 완료된 산출물

| 파일 | 내용 | 커밋 |
|------|------|------|
| `docs/superpowers/specs/2026-06-26-nbu-dashboard-design.md` | 설계 문서 (확정) | 3a3ee07 |
| `design/mockup-dashboard.html` | Admin Overview 전체 시안 (실데이터·Chart.js) | 3a3ee07 |
| `design/tokens/index.html` 외 시안 4종 | 디자인 토큰·페이지·컴포넌트 | 3a3ee07 |
| `docs/superpowers/plans/2026-06-26-nbu-backend-collector.md` | **Plan 1/3 구현 계획 (8 태스크 TDD)** | 83bf8c9 |
| 폰트 | Pretendard로 교체 (한글 지원) | 0a3c47a |

- **git.** master 브랜치, 워킹트리 깨끗(uncommitted 없음). HEAD = `83bf8c9`.
- **claude.ai/design.** "NBU Dashboard Design System" 프로젝트에 시안 6종 동기화 완료 (projectId `41520d00-9e26-4195-87ba-90401e71f74f`).

## ★ 다음 액션 (여기서 재개) ★

### 1. 막힌 지점 — 사용자 답변 받기

구현 실행(subagent-driven-development) 직전 환경 점검에서 **PostgreSQL·Docker 모두 미설치** 확인. Python 3.13/3.14만 있음. 계획은 PG 특화 기능(`ON CONFLICT` upsert, `TIMESTAMPTZ`)을 써서 SQLite 대체가 설계 위반이므로, 테스트용 PostgreSQL이 반드시 필요.

**사용자에게 물어야 할 미해결 질문 2개.**

1. **PostgreSQL 준비 방식** — ① winget 설치(권장, 폐쇄망에도 어차피 필요) / ② 사용자가 수동 설치 후 알림 / ③ DB 불필요한 Task 1·3·4만 먼저 구현하고 DB 태스크는 보류
2. **작업 브랜치** — ① feature 브랜치 생성(권장) / ② master 직접

> 직전 세션에서 이 2개를 AskUserQuestion으로 물었으나 사용자가 "작업 상태 요약"을 먼저 요청해 답변 보류 상태.

### 2. 답변 후 진행

- **subagent-driven-development 스킬**로 Plan 1을 태스크별 실행 (사용자가 실행 방식 "1. Subagent-Driven" 선택 완료).
- 태스크마다 implementer subagent 디스패치 → review → fix 루프.
- PostgreSQL 준비되면 `createdb nbu_dashboard_test` (또는 동등) 먼저.
- 진행 상황은 `.superpowers/sdd/progress.md` ledger에 기록(아직 없음 = Task 1부터 시작).

## Plan 1 태스크 개요 (상세는 계획 파일 참조)

1. 스캐폴딩 + config (DB 불필요)
2. DB 모델 5종 + 테스트 fixture (**PG 필요**)
3. NBU 응답 정규화 순수 함수 (DB 불필요)
4. NBU API 클라이언트 httpx (DB 불필요)
5. Repository upsert/insert/log (**PG 필요**)
6. Collector 오케스트레이션 (**PG 필요**)
7. Scheduler APScheduler (**PG 필요**)
8. DB 초기화·시드 스크립트 (**PG 필요**)

→ DB 없이 선행 가능한 태스크. **1, 3, 4**. (질문 ③ 선택 시 이것부터)

## 핵심 결정사항 (재논의 불필요)

- 스택. FastAPI + PostgreSQL 15+ + SQLAlchemy 2.0 + psycopg3 + APScheduler + React/Vite + Chart.js
- 수집. 하루 2회(07:00/19:00) + 수동, JOBS·FETB·FAIL 3종, `(job_id, master_server)` upsert
- 역할. Admin / IT Staff / Management 3종 차별 뷰
- 마스터 서버 4대. onsitenba, onsitenbua3, onsitenbua4, onsitenbua5
- 폰트. Pretendard(한글) + IBM Plex Mono(숫자/영문)
- 디자인. SBL 브랜드 가이드 적용, EN/KO·Light/Dark
- 실데이터 기준. 1,094잡/회, 실패 36, 성공률 96.7%, 496정책, FETB 97.6GB

## 후속 계획 (아직 미작성)

- **Plan 2.** FastAPI 앱 + JWT 인증 + 역할별 엔드포인트 + 스케줄/수동수집 API
- **Plan 3.** React SPA + 역할별 라우팅 + Chart.js + 테마/언어 + StaticFiles 서빙

## 주의점

- 폐쇄망 Windows VM 타겟. 모든 패키지 사전 번들 반입.
- `sample_data.html`(277KB)은 실제 1회 수집 샘플. 토큰 초과로 직접 Read 불가 → Python 스크립트로 파싱할 것.
- NBU FETB·FAIL 엔드포인트 경로는 실 환경 검증 전 잠정값(`nbu_client.py` 주석 참조).
