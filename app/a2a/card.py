"""A2A Agent Card — 구조 검증·JWS 서명·버전 협상. (Day072 Agent Card, Day073 서명·협상)

Agent Card = 에이전트의 명함(/.well-known/agent-card.json). 받는 쪽은
1) 형식 검증(필수 필드·HTTPS 엔드포인트) 2) 서명 검증(사전에 등록한 제휴사 공개키로 — 카드에 실려 온 키는 믿지 않는다)
3) 버전 협상(공통 최고 버전) 4) 필요한 스킬 확인 순서로 협업 여부를 정한다.
필드는 교육용으로 핵심만 담았고 실제 구현은 A2A 공식 규격(v1.0)·SDK 스키마를 따른다.
"""
from __future__ import annotations

import hashlib
import json

import jwt
from cryptography.hazmat.primitives.asymmetric import ec
from pydantic import BaseModel, Field, HttpUrl, field_validator

SUPPORTED_VERSIONS = ["1.0", "0.3"]


class Skill(BaseModel):
    id: str = Field(pattern=r"^[a-z0-9_-]+$")
    name: str
    description: str = Field(min_length=5)
    tags: list[str] = Field(default_factory=list)
    examples: list[str] = Field(default_factory=list)


class Capabilities(BaseModel):
    streaming: bool = False
    push_notifications: bool = False


class Interface(BaseModel):
    url: HttpUrl
    transport: str = "JSONRPC"


class AgentCard(BaseModel):
    name: str
    description: str
    version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    protocol_versions: list[str] = Field(min_length=1)
    interfaces: list[Interface] = Field(min_length=1)
    capabilities: Capabilities = Capabilities()
    skills: list[Skill] = Field(min_length=1)
    security_schemes: dict[str, dict] = Field(default_factory=dict)
    provider: str = ""

    @field_validator("interfaces")
    @classmethod
    def https_only(cls, v: list[Interface]) -> list[Interface]:
        for i in v:
            u = str(i.url)
            if not (u.startswith("https://") or u.startswith("http://127.0.0.1") or u.startswith("http://localhost")
                    or u.startswith("http://testserver")):
                raise ValueError(f"HTTPS가 아닌 엔드포인트: {u}")
        return v


def canonical(card: dict) -> str:
    body = {k: v for k, v in card.items() if k != "signatures"}
    return json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sign_card(card: dict, private_key, kid: str) -> dict:
    token = jwt.encode({"card": canonical(card)}, private_key, algorithm="ES256", headers={"kid": kid})
    return card | {"signatures": [{"kid": kid, "jws": token}]}


def verify_card(card: dict, public_keys: dict) -> tuple[bool, str]:
    sigs = card.get("signatures") or []
    if not sigs:
        return False, "서명 없음"
    sig = sigs[0]
    key = public_keys.get(sig.get("kid"))
    if key is None:
        return False, f"등록되지 않은 서명 키: {sig.get('kid')}"
    try:
        payload = jwt.decode(sig["jws"], key, algorithms=["ES256"])
    except jwt.PyJWTError:
        return False, "서명 검증 실패"
    if payload.get("card") != canonical(card):
        return False, "내용 변조"
    return True, "신뢰"


def negotiate(mine: list[str], theirs: list[str]) -> str | None:
    common = set(mine) & set(theirs)
    return max(common, key=lambda v: tuple(int(x) for x in v.split("."))) if common else None


def derive_key(seed: str):
    """시연용 결정적 키(같은 씨앗 → 같은 키). 운영에서는 HSM·KMS 에 둔 키를 쓴다."""
    n = int.from_bytes(hashlib.sha256(seed.encode()).digest(), "big") % (2**255) + 1
    return ec.derive_private_key(n, ec.SECP256R1())


def card_hash(card: dict) -> str:
    return hashlib.sha256(canonical(card).encode()).hexdigest()[:12]
