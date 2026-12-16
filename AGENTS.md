# trippick — 작업 인계 문서

여행 계획 검증 멀티에이전트 플랫폼(carpick 변환). 라이브: Streamlit Cloud · GitHub: https://github.com/codelabai/trippick (branch `main`).

## 실행 · 검증

- 실행: `run.bat` 또는 `streamlit run ui/app.py --server.port 8501` — 인가 서버(:8051)·API(:8050)·제휴사 A2A(:8052 여유캐피탈 · :8053 안심여행보험)는 화면이 자동으로 띄운다(boot_api, `app/` 코드 해시가 바뀌면 재기동).
- 테스트: `PYTHONUTF8=1 .venv/Scripts/python -m pytest tests/ -q` (90개 수집, 약 30초 — 선택 DB·외부 서비스 왕복 시험은 환경이 없으면 skip)
- 고객 검증 요청은 고객·패키지당 열린 실행 1개다(`runner.is_open_run`: running·서명/감사 대기·유효기간 안의 published). 고객이 같은 패키지를 다시 요청하면 409, 밤사이 배치는 실패로 끝난 실행 외에 같은 고객·패키지 실행이 있으면(닫힌 것 포함) 새로 만들지 않는다 — 요청 데이터는 매일 같은 내용으로 생성되므로 Postgres 원장에 같은 내용이 계속 쌓이는 것을 막는다. 고객 결정·반려·실패·유효기간 만료 뒤에는 고객이 직접 다시 요청할 수 있다.
- 평가: `PYTHONUTF8=1 .venv/Scripts/python -m eval.run_eval` (골든 25 + Release Gate 8종). 다시 돌리면 `eval/report.*`·`docs/governance/*` 의 시간 수치만 바뀐다 — 의미 있는 변화가 없으면 커밋하지 말고 되돌릴 것.
- 린트: `.venv/Scripts/python -m pyflakes ui/ app/`
- 상태 초기화: 파일 상태는 `data/state/v<버전>/<날짜>`(git 무시). 로컬은 서버 끄고 폴더 삭제, 라이브 파일 상태는 `app/config.py` 의 `STATE_VERSION` 을 올려 푸시하면 초기화된다. **DATABASE_URL 모드(Neon 라이브)에서는 운영 콘솔 '데모 상태 초기화' 버튼 또는 `POST /ops/demo/reset`(ops:admin step-up 필요)** — 실행을 지우지 않고 **보관**(`archived`) 처리하고, 결제된 예약금은 전액 환불·잡아 둔 좌석은 해제·장애 주입을 해제한 뒤 밤사이 요청을 다시 처리한다. 원장 기록은 지우지 않으며, 보관된 실행은 검증 라인·고객 화면에서 숨기고 재개(서명·예약)는 409로 막는다. 배치 재처리 판단(`any_customer_run`)도 보관분은 건너뛴다(2026-12-16 추가).

## 선택형 DB 백엔드 (2026-12-15 추가 — Neon PostgreSQL · Upstash Redis · Neo4j)

- 아무것도 설정하지 않으면 기존 파일(SQLite/JSONL)·메모리·인메모리 그래프로 전체 기능이 돌아간다. 세 DB는 독립적으로 켜진다.
  - `DATABASE_URL`(또는 `TRIP_DATABASE_URL`/`NEON_DATABASE_URL`) → 실행 원장·검증서·예약·티켓·피드백(`app/agents/store.py`) + commerce 원장(`app/mcp/commerce_store.py`) + LangGraph PostgresSaver 체크포인트(`app/agents/runner.py`).
  - `REDIS_URL`(또는 `UPSTASH_REDIS_URL`, rediss TLS) → 챗 시맨틱 캐시·멀티턴 대화 상태(`app/cache.py`). 캐시 put 은 LLM 다듬기 **뒤** — Redis 는 넣는 순간 직렬화된다.
  - `NEO4J_URI`·`NEO4J_USER`·`NEO4J_PASSWORD` → Knowledge Lake 구축 때 `NEO4J_SCOPE` 범위를 지우고 그래프를 다시 쓴 뒤 Text2Cypher 를 Neo4j 에서 실행(`app/graph/neo4j_store.py`). 관계 `class_rank`·`scope` 필터가 인메모리 권한 규칙을 재현한다.
- 기동 연결 실패는 파일/메모리로 대체하되 `/health`·운영 콘솔 대시보드의 `persistence`에 실제 backend를 표시한다. 한번 Postgres 로 뜬 프로세스의 쓰기 실패는 파일로 몰래 바꾸지 않고 오류를 낸다.
- 파일 원장 이관: `PYTHONUTF8=1 .venv/Scripts/python -m app.migrate_postgres --state-dir data\state2\<날짜>` 또는 `--all-state-dirs`. 기존 `checkpoints.sqlite` 의 LangGraph 직렬화 상태는 이관하지 않는다.
- 테스트는 conftest 가 DB 환경 변수를 비워 기본적으로 파일·메모리다. 전체 앱을 실제 DB 모드로 돌릴 때만 `TRIP_TEST_USE_ENV_DB=1` 을 함께 준다. 실DB 왕복 선택값은 `.env.example` 7절.
- 이 PC 검증: pgserver 임시 PostgreSQL 원장/commerce/체크포인트 + 전체 pytest + 모의 eval(골든 25/25 · Gate 8/8), fakeredis Redis 명령 왕복. 실제 Neon·Upstash·Neo4j AuraDB 계정 연결은 아직 미검증.
- 주의: `NEO4J_USER` 기본값은 neo4j 라서 설정 여부 판단에는 쓰지 않는다(URI·password만). Neo4j 질의에는 반드시 scope 필터가 필요하다 — 같은 AuraDB 를 다른 프로젝트와 나눠 쓸 수 있기 때문이다. Postgres 테이블명은 프로젝트 접두어가 없으므로 Neon database/branch는 프로젝트별로 분리한다. Redis 키는 `trippick:` 접두어다.

## 계정 (비밀번호 전부 demo1234)

- 고객: gaon(문가온) · haram(배하람) · eungyeol(차은결)
- 직원: kim.plan(수원 컨설턴트) · hong.plan(부산·대전 수석) · park.qa(품질감사) · lee.cs(상담) · choi.ops(운영)
- 지점 → 컨설턴트(data/manifest.json branches): 서울·수원 = kim.plan, 부산·대전 = hong.plan. 컨설턴트는 자기 지점 상품만 본다.

## UI 디자인 시스템 (2026-12-14 전면 개편 — '공항 출발 라운지' 콘셉트)

- **구조**: `ui/app.py`(부팅·라우터) → `tp_shell.topbar()`(전 페이지 공통 상단바) → `tp_public`(랜딩·로그인·가입) / `tp_customer`(고객 앱) / `tp_staff`(검증 라인·운영 콘솔). 공용 부품은 `tp_kit`, 세션·OAuth·이동(`go()`)은 `tp_client`.
- **이동**: `ss.page` 하나로 라우팅한다. 고객 `browse`(+`ss.vid` 상세) · `reports`(+`ss.rid` 검증서) · `chat` · `profile`. 직원 `line` · `auditq` · `trace` · `audit` · `tickets` · `ops`(운영 콘솔 하위 탭은 `ss.ops_tab`). 로그인 직후 첫 화면은 `tp_client.HOME`.
- **Tailwind**: `ui/tailwind.css` 는 미리 컴파일해 커밋한다(Streamlit Cloud 에 Node 불필요). ui/*.py 의 클래스를 바꾸면 `npm install` 후 `npm run build:css`. preflight 는 꺼져 있고 테마 색(night·teal·coral·sky·leaf·rose…)은 `ui/tailwind.config.js`. 클래스는 완전한 문자열로 쓸 것(f"bg-{tone}" 금지 — `tp_kit.TONE` 같은 맵 사용).
- **theme.css**: Streamlit 위젯 재단장 + 여행 테마 장식(출발 안내판·탑승권·엽서·여권 도장·수하물 태그·CSS 게이지). **CSS 파일에 `<` 문자를 쓰지 말 것** — st.html 의 DOMPurify 가 style 태그를 통째로 지운다(주석 포함).
- **HTML 은 `tp_kit.html()`(= st.html)**. 위젯이 들어가는 카드는 HTML 로 감싸지 말고 `st.container(key=...)` → CSS `.st-key-<키>`. 키 접두사: `sec-`(전폭 섹션) `pg-`(페이지 셸) `card-`(카드) `acct-`(계정 행) `pk-`(패키지 카드) `rc-`(내 검증서) `lane-`/`kc-`/`ksel-`(칸반) `tk-`(상담). 키의 `.` 은 클래스에서 `-` 로 바뀐다(`acct-kim.plan` → `.st-key-acct-kim-plan`).
- **st.html 은 인라인 `<svg>` 와 `data:image/svg+xml` 이미지를 지운다.** 점수 게이지는 CSS(conic-gradient), 에이전트 흐름도는 `st.graphviz_chart`(`tp_kit.graph_dot`)로 그린다. 아이콘은 Font Awesome `<i>` 를 쓴다.
- **위젯 기본값**: 세션 값으로 미리 채우는 위젯(둘러보기 필터 `f_*`, `a2a_mode`, `ops_tab`)에는 기본값 인자를 주지 말 것 — 둘 다 주면 Streamlit 이 경고한다. `ss.setdefault` 로 먼저 채운다.
- **폰트·아이콘·사진**: 본문 Pretendard(눈누, config.toml `font`) · 영문 장식 Playfair Display · 탑승권 숫자 Space Mono · 손글씨 Nanum Pen Script(구글, @import) · Font Awesome 6.5.2 free(@import — 이름이 free 세트에 있는지 확인할 것, 예: `file-magnifying-glass` 는 없다) · 사진 Unsplash(`tp_kit.IMG`/`DEST`, 패키지 이름 첫 단어 → 공항 코드·사진).
- **파비콘·로고**: `ui/assets/mark.svg`·`favicon.png`·`favicon-32.png`·`apple-touch-icon.png`(index.html 포트폴리오도 사용). 고치려면 `python ui/assets/make_brand.py`(Playwright Chromium 으로 같은 SVG 를 PNG 로 렌더링).
- **스크린샷 검증**: `pip install playwright && playwright install chromium` 후 1440 · 900 · 390 폭으로 확인. Streamlit 은 `main.stMain` 이 스크롤하므로 full_page 대신 뷰포트 높이를 크게 잡고, Unsplash 사진이 로드되도록 몇 초 기다린다.
- **파이썬 UI 모듈을 고친 뒤에는 Streamlit 을 재시작**하고 확인할 것 — 브라우저 세션이 없을 때 고친 모듈은 다시 불러오지 않아 옛 화면이 보일 수 있다(CSS 는 매 실행 다시 읽어서 바로 반영된다).

## 로그인 (상용 구조, 2026-12-16)
- 입구가 둘이다: 고객 = 고객 로그인(클라이언트 `trippick-app`), 임직원 = 임직원 출입 `?entry=desk`(`trippick-desk`). 인가 서버·API 가 역할과 클라이언트를 대조한다(`app/security/clients.py`). 시연 계정 목록은 `DEMO_LOGIN=1`(기본)일 때만, 연속 5회 실패 시 5분 잠금, step-up 은 비밀번호 재입력 + 10분 토큰, 로그인 감사는 `state_dir/auth_audit.jsonl`. 빈 비밀번호는 `tp_client.step_up` 이 화면에서 먼저 막는다 — 그대로 보내면 인가 서버가 password missing 422를 돌려준다.
- 평가는 `.env` 의 실제 LLM 키를 쓰지 않게 돌릴 것 — Git Bash 의 `GEMINI_API_KEY= ...` 는 빈 값이 전달되지 않아 실제 키로 호출된다. 파이썬 안에서 `os.environ[k] = ""` 후 `runpy.run_module("eval.run_eval")`.
