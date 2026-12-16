"""환경 설정. (Day006 프로젝트 구조, Day007 설정 주입, Day096 개발 환경)

값이 없으면 모두 모의(mock)·메모리 모드로 동작한다. 키·URL 을 넣으면 실제 서비스로 바뀐다.
"""
from __future__ import annotations

import datetime as dt
import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
PINNED = dt.date(2027, 6, 22)   # data/raw 를 만든 기준일 (테스트·평가 고정값)
STATE_VERSION = 2   # 상태 폴더 버전 — 라이브는 재배포해도 git 미추적 상태가 남으므로, 초기화가 필요하면 올린다


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default)


def _today() -> dt.date:
    v = _env("TRIP_TODAY")
    return dt.date.fromisoformat(v) if v else dt.date.today()


@dataclass(frozen=True)
class Settings:
    gemini_key: str = field(default_factory=lambda: _env("GEMINI_API_KEY"))
    openai_key: str = field(default_factory=lambda: _env("OPENAI_API_KEY"))
    # Gemini 모델 등급(라우팅) — 제공자가 모델을 내리면 환경 변수로만 바꾼다. gemini-2.5-* 는 2026-12 새 사용자에게 404
    gemini_model_small: str = field(default_factory=lambda: _env("GEMINI_MODEL_SMALL", "gemini-3.5-flash-lite"))
    gemini_model_medium: str = field(default_factory=lambda: _env("GEMINI_MODEL_MEDIUM", "gemini-3.5-flash"))
    gemini_model_large: str = field(default_factory=lambda: _env("GEMINI_MODEL_LARGE", "gemini-pro-latest"))
    redis_url: str = field(default_factory=lambda: _env("UPSTASH_REDIS_URL") or _env("REDIS_URL"))       # 챗 시맨틱 캐시·대화 맥락
    database_url: str = field(default_factory=lambda: _env("TRIP_DATABASE_URL") or _env("NEON_DATABASE_URL") or _env("DATABASE_URL"))
    neo4j_uri: str = field(default_factory=lambda: _env("NEO4J_URI"))
    neo4j_user: str = field(default_factory=lambda: _env("NEO4J_USERNAME") or _env("NEO4J_USER") or "neo4j")
    neo4j_password: str = field(default_factory=lambda: _env("NEO4J_PASSWORD"))
    neo4j_database: str = field(default_factory=lambda: _env("NEO4J_DATABASE"))  # 비우면 서버 기본 DB — AuraDB Free 의 데이터베이스 이름은 인스턴스 id
    neo4j_scope: str = field(default_factory=lambda: _env("NEO4J_SCOPE", "trippick"))
    as_url: str = field(default_factory=lambda: _env("AS_URL", "http://127.0.0.1:8051"))                 # 인가 서버
    capital_url: str = field(default_factory=lambda: _env("CAPITAL_URL", "http://127.0.0.1:8052"))       # 제휴사: 여유캐피탈(할부)
    insurance_url: str = field(default_factory=lambda: _env("INSURANCE_URL", "http://127.0.0.1:8053"))   # 제휴사: 안심여행보험(보험료)
    resource_uri: str = field(default_factory=lambda: _env("RESOURCE_URI", "https://trippick.trippick.local/api"))
    gateway_aud: str = field(default_factory=lambda: _env("GATEWAY_AUD", "https://gateway.trippick.local/mcp"))
    state_dir_env: str = field(default_factory=lambda: _env("TRIP_STATE_DIR"))
    # 기준일 = 판정을 만드는 날. 화면·API 는 실제 오늘, 테스트·평가는 TRIP_TODAY=2027-06-22 로 고정한다.
    today: dt.date = field(default_factory=_today)
    worker_on: bool = field(default_factory=lambda: _env("TRIP_WORKER", "1") == "1")    # 밤사이 접수된 판정 요청 처리 작업자
    bucket_capacity: int = 20
    # 로그인 보호(Day010 제한 · Day087) — 연속 실패가 이만큼이면 그 아이디를 잠근다. 시연 비밀번호는 환경 변수로 바꾼다.
    login_max_fails: int = field(default_factory=lambda: int(_env("LOGIN_MAX_FAILS", "5")))
    login_lock_sec: int = field(default_factory=lambda: int(_env("LOGIN_LOCK_SEC", "300")))
    demo_password: str = field(default_factory=lambda: _env("DEMO_PASSWORD", "demo1234"))
    bucket_refill_per_sec: float = 1.0
    gateway_per_min: int = 600              # Gateway 주체별 분당 Tool 호출 한도(판정 1건 ≈ 20회)
    max_revisions: int = 2                  # critic → writer 재작성 상한 (Day104)
    budget_per_verdict_usd: float = 0.02    # 판정 1건 비용 상한 (Day089 FinOps)
    budget_daily_usd: float = 5.0
    deposit_won: int = 100_000              # 가계약금
    hold_hours: int = 48
    report_valid_days: int = 7
    inspection_valid_days: int = 120
    top_k: int = 4
    min_evidence: float = 0.30
    cache_ttl_sec: int = 600
    session_ttl_sec: int = 1800

    @property
    def data_dir(self) -> Path:
        """기준일이 고정값이면 커밋된 data/ 를, 아니면 기준일 데이터를 data/live/<기준일>/ 에 만들어 쓴다."""
        if self.today == PINNED:
            return ROOT / "data"
        live = ROOT / "data" / "live" / self.today.isoformat()
        if not (live / "manifest.json").exists():
            import importlib.util
            spec = importlib.util.spec_from_file_location("make_data", ROOT / "data" / "make_data.py")
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            mod.generate(self.today, live)
        return live

    @property
    def state_dir(self) -> Path:
        """실행 상태(체크포인트·실행 원장·발행함·결제함). 테스트는 TRIP_STATE_DIR 로 임시 폴더를 준다."""
        p = (Path(self.state_dir_env) if self.state_dir_env
             else ROOT / "data" / "state" / f"v{STATE_VERSION}" / self.today.isoformat())
        p.mkdir(parents=True, exist_ok=True)
        return p


settings = Settings()
