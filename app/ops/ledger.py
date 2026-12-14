"""FinOps — 토큰 회계·예산·모델 라우팅·비용 최적화. (Day042 비용, Day089 FinOps, Day090 캐싱·Batch, Day111)

- 모든 LLM 호출을 (실행, 고객, 에이전트, 모델 등급, 입력·출력 토큰)으로 기록한다 → 고객별·에이전트별·모델별 비용
- 예산: 검증 1건 상한·하루 상한. 넘으면 비싼 모델 대신 작은 모델로 내리고(라우팅), 그래도 넘으면 LLM 없이 추출형으로 쓴다
- 라우팅: 사실은 Tool 이 가져오고 LLM 은 다듬기만 하므로 기본은 small, critic 반려 2회째 재작성부터 한 단계(medium) 올린다
- 검증 작업 큐는 Batch API(50% 할인)·프롬프트 캐싱(공통 접두부 10% 단가)을 쓴다고 가정해 절감액을 함께 계산한다
단가는 교육용 예시값(USD / 1M tokens)이다.
"""
from __future__ import annotations

import json
import threading
import time
from collections import defaultdict
from dataclasses import asdict, dataclass

from ..config import settings

PRICES = {"small": (0.25, 1.25), "medium": (3.0, 15.0), "large": (15.0, 75.0), "mock": (0.0, 0.0)}
MODEL_NAMES = {"small": settings.gemini_model_small, "medium": settings.gemini_model_medium, "large": settings.gemini_model_large,
               "mock": "mock-extractive"}
TIERS = ["small", "medium", "large"]
BATCH_DISCOUNT, CACHE_READ_RATIO = 0.5, 0.1


def cost(model: str, tin: int, tout: int) -> float:
    pin, pout = PRICES[model]
    return tin / 1e6 * pin + tout / 1e6 * pout


def tokens_of(text: str) -> int:
    return max(1, len(text) // 2)        # 한국어 대략치(글자 2개 ≈ 1토큰)


@dataclass
class Usage:
    run_id: str
    customer_id: str
    agent: str
    model: str
    tin: int
    tout: int
    priced_as: str = ""      # 모의 모드에서도 '실제 모델이면 얼마'를 같이 기록한다
    ts: float = 0.0

    @property
    def cost(self) -> float:
        return cost(self.priced_as or self.model, self.tin, self.tout)


class Ledger:
    def __init__(self):
        self.rows: list[Usage] = []
        self._lock = threading.Lock()
        self._loaded = False

    def _path(self):
        return settings.state_dir / "ledger.jsonl"

    def load(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        p = self._path()
        if p.exists():
            self.rows = [Usage(**json.loads(l)) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]

    def record(self, u: Usage) -> Usage:
        self.load()
        u.ts = u.ts or time.time()
        with self._lock:
            self.rows.append(u)
            with self._path().open("a", encoding="utf-8") as f:
                f.write(json.dumps(asdict(u), ensure_ascii=False) + "\n")
        return u

    def run_cost(self, run_id: str) -> float:
        self.load()
        return round(sum(r.cost for r in self.rows if r.run_id == run_id), 6)

    def run_tokens(self, run_id: str) -> tuple[int, int]:
        rows = [r for r in self.rows if r.run_id == run_id]
        return sum(r.tin for r in rows), sum(r.tout for r in rows)

    def daily_cost(self) -> float:
        self.load()
        return round(sum(r.cost for r in self.rows), 6)

    def by(self, key: str) -> dict[str, float]:
        self.load()
        agg: dict = defaultdict(float)
        for r in self.rows:
            agg[getattr(r, key) if key != "model" else (r.priced_as or r.model)] += r.cost
        return {k: round(v, 6) for k, v in sorted(agg.items())}

    def summary(self) -> dict:
        self.load()
        runs = {r.run_id for r in self.rows}
        total = sum(r.cost for r in self.rows)
        per = total / max(len(runs), 1)
        tin = sum(r.tin for r in self.rows)
        return {"total_usd": round(total, 5), "runs": len(runs), "per_verdict_usd": round(per, 5),
                "tokens_in": tin, "tokens_out": sum(r.tout for r in self.rows), "by_agent": self.by("agent"),
                "by_model": self.by("model"), "by_customer": self.by("customer_id"),
                "batch_saving_usd": round(total * BATCH_DISCOUNT, 5),
                "cache_saving_usd": round(sum(cost(r.priced_as or r.model, int(r.tin * 0.6), 0) * (1 - CACHE_READ_RATIO) for r in self.rows), 5),
                "budget_per_verdict": settings.budget_per_verdict_usd, "budget_daily": settings.budget_daily_usd}


LEDGER = Ledger()


def route(agent: str, escalate: int = 0, run_id: str = "") -> str:
    """에이전트·재작성 횟수·예산으로 모델 등급을 고른다. (Day089)"""
    base = {"inspector": "small", "historian": "small", "appraiser": "small", "critic": "small", "writer": "small", "chat": "small"}.get(agent, "small")
    tier = TIERS[min(TIERS.index(base) + escalate, len(TIERS) - 1)]
    if run_id and LEDGER.run_cost(run_id) > settings.budget_per_verdict_usd * 0.8:
        tier = "small"                 # 예산 80% 를 넘으면 가장 싼 모델로
    if LEDGER.daily_cost() > settings.budget_daily_usd:
        tier = "small"
    return tier
