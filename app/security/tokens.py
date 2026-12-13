"""토큰 검증(리소스 API·Gateway 공용)과 토큰 교환 클라이언트. (Day011 PRM, Day012 aud, Day013 confused deputy, Day016, Day017 OBO)

인가 서버가 RS256 으로 서명한 토큰을 공개키(JWKS)로 검증한다. 서명 비밀키는 인가 서버만 가진다.
- 401 invalid_token: 없음·만료·위조·aud 불일치(API 용 토큰을 Gateway 에, Gateway 용 토큰을 API 에 넣어도 막힌다)
- 403 insufficient_scope: 토큰은 정상이지만 필요한 scope 가 없음 — 필요 scope 를 힌트로 실어 보낸다
"""
from __future__ import annotations

import json
import time

import httpx
import jwt
from jwt import PyJWK

from ..config import settings
from ..domain import Principal

_jwks_cache: dict = {"fetched_at": 0.0, "keys": {}}
JWKS_TTL = 300
_as_client: dict = {"client": None}   # 테스트에서 프로세스 내 인가 서버(TestClient)를 꽂는다


def _fetch_jwks() -> dict:
    if time.time() - _jwks_cache["fetched_at"] < JWKS_TTL and _jwks_cache["keys"]:
        return _jwks_cache["keys"]
    r = httpx.get(f"{settings.as_url}/jwks.json", timeout=5)
    r.raise_for_status()
    keys = {k["kid"]: PyJWK.from_dict(k) for k in r.json()["keys"]}
    _jwks_cache.update(fetched_at=time.time(), keys=keys)
    return keys


def inject_test_keys(keys: dict) -> None:
    _jwks_cache.update(fetched_at=time.time() + 10**9, keys=keys)


def use_as_client(client) -> None:
    _as_client["client"] = client


class TokenError(Exception):
    def __init__(self, error: str, desc: str, status: int = 401, scope: str = ""):
        super().__init__(desc)
        self.error, self.desc, self.status, self.scope = error, desc, status, scope


def decode(token: str, audience: str) -> dict:
    try:
        keys = _fetch_jwks()
    except (httpx.HTTPError, KeyError):
        raise TokenError("server_error", "인가 서버의 공개키를 가져올 수 없습니다", 503) from None
    try:
        header = jwt.get_unverified_header(token)
        key = keys.get(header.get("kid"), next(iter(keys.values()), None))
        return jwt.decode(token, key.key, algorithms=["RS256"], audience=audience, issuer=settings.as_url)
    except jwt.ExpiredSignatureError:
        raise TokenError("invalid_token", "토큰이 만료되었습니다") from None
    except jwt.InvalidAudienceError:
        raise TokenError("invalid_token", "이 서버용으로 발급된 토큰이 아닙니다(aud 불일치)") from None
    except jwt.InvalidTokenError as e:
        raise TokenError("invalid_token", f"유효하지 않은 토큰입니다: {type(e).__name__}") from None


def verify(token: str, required_scopes: set[str] | None = None, audience: str | None = None) -> tuple[Principal, dict]:
    """RS256 서명·iss·aud·만료·scope 를 검증해 (사용자, 클레임)을 돌려준다."""
    data = decode(token, audience or settings.resource_uri)
    scope = frozenset(data.get("scope", "").split())
    missing = (required_scopes or set()) - scope
    if missing:
        need = " ".join(sorted((required_scopes or set()) | scope))
        raise TokenError("insufficient_scope", f"이 작업에는 추가 권한이 필요합니다: {' '.join(sorted(missing))}", 403, need)
    p = Principal(data["sub"], data.get("name", data["sub"]), data.get("role", ""), data.get("customer_id", ""), scope)
    return p, data


# ---------------------------------------------------------------- 토큰 교환(OBO) 클라이언트 — API 가 인가 서버에 요청
API_CLIENT = "trippick-api"


def _post_token(form: dict) -> dict:
    c = _as_client["client"]
    if c is not None:
        r = c.post("/token", data=form)
    else:
        r = httpx.post(f"{settings.as_url}/token", data=form, timeout=10)
    if r.status_code != 200:
        detail = r.json().get("detail", {}) if r.headers.get("content-type", "").startswith("application/json") else {}
        raise TokenError(detail.get("error", "exchange_failed"), detail.get("error_description", r.text[:200]), 403)
    return r.json()


def exchange(subject_token: str, scope: str, approval: dict | None = None, consent: list[str] | None = None) -> str:
    """사용자·서비스 토큰 → Gateway 용 위임 토큰(RFC 8693). 승인 토큰이면 approval 에 run_id·report_hash(+거래 조건).
    consent: 고객이 동의한 제휴 견적(loan·insurance) — 에이전트 토큰의 consent 클레임이 된다."""
    from .aserver import API_SECRET
    form = {"grant_type": "urn:ietf:params:oauth:grant-type:token-exchange", "client_id": API_CLIENT,
            "client_secret": API_SECRET, "subject_token": subject_token, "audience": settings.gateway_aud, "scope": scope}
    if approval:
        form["approval"] = json.dumps(approval)
    if consent:
        form["consent"] = json.dumps(sorted(consent))
    return _post_token(form)["access_token"]


def service_token(scope: str = "run:create ops:read") -> str:
    """판정 작업자(밤사이 접수된 요청 처리)의 서비스 토큰(client_credentials)."""
    from .aserver import SERVICE_SECRET
    return _post_token({"grant_type": "client_credentials", "client_id": "trippick-worker",
                        "client_secret": SERVICE_SECRET, "scope": scope})["access_token"]
