"""도메인 규칙 — 사용자·지점 관계·문서 분류·여행 상품 마스터. (Day033 권한, Day093 요구사항, Day102 역할 분리)

권한은 세 겹이다.
1) 문서 분류(Knowledge Lake): public(고객 공개) < internal(사내) < restricted(제한: 원가·상담 기록·감사)
   - 고객·문의 챗은 public 만. 검증 에이전트는 internal 까지(가격 산정 기준을 써야 하므로) — 원가는 절대 못 본다
   - 여행 검증 컨설턴트·상담원·운영은 internal, 품질감사는 restricted 까지
2) 관계: 여행 검증 컨설턴트는 자기 지점 패키지의 검증만 서명한다(지점 배정은 데이터가 정한다). 고객은 자기 검증·자기 정보만.
3) Tool scope(Gateway): 에이전트 토큰은 위임받은 scope 만. 발행(commerce:publish)·결제(commerce:deal)는 사람 승인 토큰에만 실린다.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache

from .config import settings

CLASS_RANK = {"public": 0, "internal": 1, "restricted": 2}
CLASS_LABEL = {"public": "고객 공개", "internal": "사내", "restricted": "제한"}
ROLE_LABEL = {"customer": "고객", "appraiser": "여행 검증 컨설턴트", "auditor": "품질감사", "counselor": "고객상담", "ops": "플랫폼 운영",
              "service": "검증 작업자"}


@dataclass(frozen=True)
class Principal:
    username: str
    name: str
    role: str                     # customer / appraiser / auditor / counselor / ops / service
    customer_id: str = ""         # 고객 계정만
    scope: frozenset = field(default_factory=frozenset)

    @property
    def max_class(self) -> str:
        return {"customer": "public", "service": "public", "appraiser": "internal", "counselor": "internal",
                "ops": "internal"}.get(self.role, "restricted")

    def can_read_class(self, cls: str) -> bool:
        return CLASS_RANK[cls] <= CLASS_RANK[self.max_class]

    @property
    def is_staff(self) -> bool:
        return self.role not in ("customer", "service")


@lru_cache(maxsize=4)
def _load(data_dir: str) -> dict:
    from pathlib import Path
    root = Path(data_dir)
    return {"manifest": json.loads((root / "manifest.json").read_text(encoding="utf-8")),
            "profiles": json.loads((root / "raw" / "customers" / "profiles.json").read_text(encoding="utf-8")),
            "requests": json.loads((root / "raw" / "customers" / "requests.json").read_text(encoding="utf-8")),
            "listings": {r["vid"]: r for r in json.loads((root / "raw" / "listings" / "listings.json").read_text(encoding="utf-8"))}}


def data() -> dict:
    return _load(str(settings.data_dir))


def models() -> dict[str, dict]:
    return data()["manifest"]["models"]


def listings() -> dict[str, dict]:
    return data()["listings"]


def customers() -> dict[str, dict]:
    """고객 프로필: 생성 데이터 + 회원가입으로 추가된 고객(가입자는 state 폴더의 jsonl 에 쌓인다)."""
    base = dict(data()["profiles"])
    path = settings.state_dir / "signup_customers.jsonl"
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                try:
                    rec = json.loads(line)
                    base[rec["customer_id"]] = rec["profile"]
                except (json.JSONDecodeError, KeyError):
                    continue
    return base


def branch_appraiser(branch: str) -> str:
    return data()["manifest"]["branches"].get(branch, "")


def appraiser_of(vid: str) -> str:
    """패키지의 담당 여행 검증 컨설턴트 — 패키지 지점 배정(데이터)이 관계의 원천이다."""
    v = listings().get(vid)
    return branch_appraiser(v["branch"]) if v else ""


def can_sign(p: Principal, vid: str) -> bool:
    return p.role == "appraiser" and appraiser_of(vid) == p.username


def can_view_run(p: Principal, run: dict) -> bool:
    if p.role == "customer":
        return run["customer_id"] == p.customer_id
    if p.role == "appraiser":
        return appraiser_of(run["vid"]) == p.username
    return p.role in ("auditor", "counselor", "ops")


# ---------------------------------------------------------------- 여행 상품·식별자 (trippick 도메인 마스터)
MODEL_ALIASES = {
    "제주 힐링 3일": ("트립픽 큐레이션", ["제주 힐링", "제주힐링", "제주 3일"]),
    "오사카 먹방 3일": ("하나투어타임", ["오사카 먹방", "오사카먹방", "오사카 3일"]),
    "도쿄 도심 4일": ("모두투어라인", ["도쿄 도심", "도쿄도심", "도쿄 4일"]),
    "다낭 휴양 5일": ("노랑풍선여행사", ["다낭 휴양", "다낭휴양", "다낭 5일"]),
    "방콕 파타야 5일": ("참좋은여행", ["방콕 파타야", "방콕파타야", "방콕 5일", "파타야"]),
    "타이베이 미식 3일": ("하나투어타임", ["타이베이 미식", "타이베이미식", "타이베이 3일", "대만 미식"]),
    "싱가포르 가족 4일": ("모두투어라인", ["싱가포르 가족", "싱가포르가족", "싱가포르 4일"]),
    "발리 휴양 6일": ("노랑풍선여행사", ["발리 휴양", "발리휴양", "발리 6일"]),
    "스위스 알프스 7일": ("알펜루트트래블", ["스위스 알프스", "스위스알프스", "스위스 7일", "알프스"]),
    "파리 로맨스 6일": ("알펜루트트래블", ["파리 로맨스", "파리로맨스", "파리 6일"]),
}
MODELS = MODEL_ALIASES   # graph 모듈 호환 이름
PARTS = ["항공", "호텔", "리조트", "현지 가이드", "현지 이동", "이동 차량", "산악열차", "수상시장 투어", "유람선", "렌터카", "호수 크루즈"]
VEHICLE_RE = re.compile(r"TP-\d{4}")
RECALL_RE = re.compile(r"TA-\d{4}-\d{3}")


def find_models(text: str) -> list[str]:
    """글에 나온 여행 상품을 정규 이름으로(긴 별칭부터 맞춰 짧은 지명이 먼저 잡히지 않게)."""
    found = []
    pairs = sorted(((a, name) for name, (_, al) in MODEL_ALIASES.items() for a in [name, *al]), key=lambda x: -len(x[0]))
    for alias, name in pairs:
        if alias in text and name not in found:
            found.append(name)
    return found


def find_parts(text: str) -> list[str]:
    squeezed = text.replace(" ", "")
    return [p for p in PARTS if p.replace(" ", "") in squeezed]


def find_vehicles(text: str) -> list[str]:
    return list(dict.fromkeys(VEHICLE_RE.findall(text.upper())))


def find_recalls(text: str) -> list[str]:
    return list(dict.fromkeys(RECALL_RE.findall(text.upper())))


def josa(word: str, pair: tuple[str, str] = ("은", "는")) -> str:
    """받침이 있으면 앞 조사(은·이·을), 없으면 뒤 조사(는·가·를)."""
    ch = word[-1]
    if "가" <= ch <= "힣":
        return pair[0] if (ord(ch) - 0xAC00) % 28 else pair[1]
    return pair[0] if ch in "013678" else pair[1]          # 숫자는 읽는 소리(영·일·삼·육·칠·팔)로


def won(manwon: float) -> str:
    return f"{manwon:,.0f}만 원"
