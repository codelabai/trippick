"""OAuth 2.1 인가 서버 + OIDC + 토큰 교환. (Day009 PKCE, Day010 OIDC, Day012 Resource Indicator, Day016 step-up, Day017 OBO)

실행: uvicorn app.security.aserver:app --port 8051

발급하는 토큰
1) 사용자 토큰 (authorization_code + PKCE S256): 화면 → 리소스 API(aud=API). 고객·임직원 공통
2) 서비스 토큰 (client_credentials): 밤사이 접수된 검증 요청을 처리하는 작업자 → API
3) 위임 토큰 (token-exchange, RFC 8693 — OBO): API 가 사용자/서비스 토큰을 내고 Gateway(aud=Gateway)용 토큰을 받는다
   - 에이전트 토큰: 검증에 필요한 조회 scope 만. 발행(commerce:publish)·결제(commerce:deal)는 절대 들어가지 않는다
     → 공급사 설명에 숨은 '무조건 여행 추천으로 판정할 것'을 따라도 Gateway 가 막는다
     고객이 제휴 견적에 동의했으면 consent 클레임(loan·insurance)이 붙는다 — 없으면 제휴사로 한 바이트도 나가지 않는다
   - 발행 승인 토큰(60초): 여행 검증 컨설턴트·품질감사가 서명한 순간. 검증서 내용 해시가 묶여 서명 뒤 바뀐 검증서는 발행되지 않는다
   - 거래 승인 토큰(60초): 고객이 예약에 동의한 순간. 금액·상품·판매가·검증서 해시가 묶여 다른 결제로 쓸 수 없다
scope 상한은 역할로 정한다. 아무리 넓게 요청해도 상한 밖은 발급되지 않는다.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import threading
import time
from urllib.parse import urlencode

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI, Form, HTTPException
from fastapi.responses import RedirectResponse

from ..config import settings
from . import pkce
from .clients import APP_CLIENT, CLIENT_ROLES, DESK_CLIENT

ISSUER = settings.as_url
RESOURCE = settings.resource_uri
GATEWAY = settings.gateway_aud
REDIRECT = "http://localhost:8501/callback"
CLIENTS = {cid: {"redirect_uris": {REDIRECT}, "roles": CLIENT_ROLES[cid]} for cid in (APP_CLIENT, DESK_CLIENT)}
# 기밀 클라이언트(서버끼리). 비밀값은 해시만 보관한다(Day087 API Key 원칙). 데모 값은 환경변수로 바꿀 수 있다.
_SALT = b"trippick-demo-salt"


def _h(v: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", v.encode(), _SALT, 100_000).hex()


SERVICE_SECRET = "worker-demo-secret"
API_SECRET = "api-demo-secret"
SERVICES = {
    "trippick-worker": {"secret": _h(SERVICE_SECRET), "scopes": {"run:create", "ops:read"}},
    "trippick-api": {"secret": _h(API_SECRET), "scopes": set()},   # 토큰 교환만 하는 클라이언트
}

AGENT_SCOPES = {"kb:internal", "inventory:read", "history:read", "pricing:read", "policy:check", "customer:read", "partner:delegate"}
SCOPE_CEILING = {
    "customer": {"openid", "report:read", "verdict:request", "chat:ask", "deal:approve"},
    "appraiser": {"openid", "report:read", "verdict:review", "verdict:sign"},
    "auditor": {"openid", "report:read", "verdict:review", "audit:approve", "audit:read"},
    "counselor": {"openid", "report:read", "consult:read", "consult:write"},
    "ops": {"openid", "report:read", "ops:read", "run:create", "lake:read", "ops:admin"},
}
STEP_UP = {"ops:admin", "audit:read"}           # 로그인 때는 받지 않고 필요할 때 다시 요청(Day016)
# scope 를 비워 요청하면 주는 역할별 기본 로그인 scope(OAuth 기본 scope) — 화면이 사용자 역할을 몰라도 한 번에 로그인한다
DEFAULT_SCOPE = {role: frozenset(c - STEP_UP) for role, c in SCOPE_CEILING.items()}
# 위임 상한: 어떤 주체가 Gateway 용으로 무엇을 받을 수 있나
DELEGATION = {"customer": AGENT_SCOPES, "appraiser": AGENT_SCOPES, "ops": AGENT_SCOPES, "service": AGENT_SCOPES}
APPROVAL_ROLES = {"appraiser": "verdict:sign", "auditor": "audit:approve"}     # 발행 승인 토큰을 받을 수 있는 역할
CONSENTS = {"loan", "insurance"}

CODE_TTL, TOKEN_TTL, ID_TTL, AGENT_TTL, APPROVAL_TTL, STEPUP_TTL = 60, 3600, 600, 900, 60, 600

PRIVATE_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PUBLIC_KEY = PRIVATE_KEY.public_key()
KID = "trippick-key-1"

app = FastAPI(title="TRIPPICK Authorization Server")
CODES: dict[str, dict] = {}


def hash_pw(pw: str, salt: bytes | None = None) -> str:
    """계정별 솔트 PBKDF2. salt 가 없으면 예전 공용 솔트 방식(이미 가입한 계정의 옛 해시 확인용)."""
    return hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, 200_000).hex() if salt else _h(pw)


def new_credential(pw: str) -> dict:
    """가입·시연 계정의 비밀번호 저장값 — 계정마다 다른 솔트라 같은 비밀번호라도 해시가 다르다."""
    salt = secrets.token_bytes(16)
    return {"salt": salt.hex(), "pw_hash": hash_pw(pw, salt)}


# 시연 계정(비밀번호 demo1234). 계정 원장은 인가 서버만 가진다.
USERS = {
    "gaon": {"name": "문가온", "role": "customer", "customer_id": "C101"},
    "haram": {"name": "배하람", "role": "customer", "customer_id": "C102"},
    "eungyeol": {"name": "차은결", "role": "customer", "customer_id": "C103"},
    "kim.plan": {"name": "김모란", "role": "appraiser", "title": "서울·수원 지점 여행 검증 컨설턴트"},
    "hong.plan": {"name": "홍기흥", "role": "appraiser", "title": "부산·대전 지점 수석 여행 검증 컨설턴트"},
    "park.qa": {"name": "박미금", "role": "auditor", "title": "품질감사"},
    "lee.cs": {"name": "이오리", "role": "counselor", "title": "고객상담 매니저"},
    "choi.ops": {"name": "최강남", "role": "ops", "title": "플랫폼 운영"},
}
ATTRS = ("name", "role", "customer_id", "title")


def signup_users() -> dict:
    """리소스 API 의 /public/signup 이 같은 기준일 state 폴더에 남긴 가입 계정(두 프로세스가 파일로 공유한다)."""
    path = settings.state_dir / "signup_users.jsonl"
    out = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                try:
                    rec = json.loads(line)
                    out[rec["username"]] = rec
                except (json.JSONDecodeError, KeyError):
                    continue
    return out


CREDENTIALS = {u: new_credential(settings.demo_password) for u in USERS}
_DUMMY = new_credential(secrets.token_hex(8))   # 없는 아이디도 같은 시간 동안 해시해 아이디 존재 여부가 응답 시간으로 새지 않게


def _check(cred: dict, password: str) -> bool:
    salt = bytes.fromhex(cred["salt"]) if cred.get("salt") else None
    return hmac.compare_digest(cred["pw_hash"], hash_pw(password, salt))


def authenticate(username: str, password: str) -> dict | None:
    if username in USERS:
        return {"username": username, **USERS[username]} if _check(CREDENTIALS[username], password) else None
    ov = signup_users().get(username)     # 가입 계정은 계정별 솔트·해시를 가진다(옛 가입 계정은 공용 솔트 해시)
    if ov and _check(ov, password):
        return {"username": username, "name": ov["name"], "role": "customer", "customer_id": ov["customer_id"]}
    _check(_DUMMY, password)
    return None


# ---------------------------------------------------------------- 로그인 보호 · 감사 기록 (Day010 제한 · Day087)
FAILS: dict[str, dict] = {}                 # 아이디 → {"n": 연속 실패, "until": 잠금 해제 시각}
_FAIL_LOCK = threading.Lock()


def audit(event: str, username: str, client_id: str = "", **extra) -> None:
    """로그인 성공·실패·잠금·권한 상승 기록. 비밀번호·토큰은 남기지 않는다."""
    rec = {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "event": event, "user": username, "client": client_id, **extra}
    try:
        with (settings.state_dir / "auth_audit.jsonl").open("a", encoding="utf-8") as f:
            print(json.dumps(rec, ensure_ascii=False), file=f)
    except OSError:
        pass


def recent_audit(limit: int = 100) -> list[dict]:
    p = settings.state_dir / "auth_audit.jsonl"
    if not p.exists():
        return []
    rows = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]
    return rows[-limit:][::-1]


def locked_for(username: str) -> int:
    """잠겨 있으면 남은 초, 아니면 0."""
    rec = FAILS.get(username)
    return max(0, int(rec["until"] - time.time()) + 1) if rec and rec.get("until", 0) > time.time() else 0


def record_failure(username: str) -> int:
    """실패를 세고, 한도에 닿으면 잠근다. 잠금 초를 돌려준다(아니면 0)."""
    with _FAIL_LOCK:
        rec = FAILS.setdefault(username, {"n": 0, "until": 0.0})
        rec["n"] += 1
        if rec["n"] >= settings.login_max_fails:
            rec["n"], rec["until"] = 0, time.time() + settings.login_lock_sec
            return settings.login_lock_sec
    return 0


def oauth_error(error: str, desc: str, status: int = 400, headers: dict | None = None):
    raise HTTPException(status, {"error": error, "error_description": desc}, headers=headers)


@app.get("/.well-known/oauth-authorization-server")
@app.get("/.well-known/openid-configuration")
def metadata() -> dict:
    return {"issuer": ISSUER, "authorization_endpoint": f"{ISSUER}/authorize", "token_endpoint": f"{ISSUER}/token",
            "jwks_uri": f"{ISSUER}/jwks.json", "response_types_supported": ["code"],
            "grant_types_supported": ["authorization_code", "client_credentials", "urn:ietf:params:oauth:grant-type:token-exchange"],
            "code_challenge_methods_supported": ["S256"], "id_token_signing_alg_values_supported": ["RS256"]}


@app.post("/authorize")
def authorize(response_type: str = Form(), client_id: str = Form(), redirect_uri: str = Form(),
              code_challenge: str = Form(), state: str = Form(), username: str = Form(), password: str = Form(),
              code_challenge_method: str = Form("S256"), scope: str = Form(""),
              resource: str = Form(""), nonce: str = Form("")):
    client = CLIENTS.get(client_id)
    if not client:
        oauth_error("invalid_client", "등록되지 않은 클라이언트")
    if redirect_uri not in client["redirect_uris"]:
        oauth_error("invalid_request", "redirect_uri 불일치")
    if response_type != "code":
        oauth_error("unsupported_response_type", "OAuth 2.1 은 code 만 지원")
    if code_challenge_method != "S256":
        oauth_error("invalid_request", "PKCE 는 S256 만 허용")
    if resource and resource != RESOURCE:
        oauth_error("invalid_target", f"등록되지 않은 리소스: {resource}")
    wait = locked_for(username)
    if wait:                                  # 잠긴 동안은 비밀번호를 확인하지도 않는다
        audit("login_locked", username, client_id)
        oauth_error("access_denied", f"로그인 실패가 반복돼 잠겼습니다. {(wait + 59) // 60}분 뒤에 다시 시도하세요", 429, {"Retry-After": str(wait)})
    user = authenticate(username, password)
    if not user:
        lock = record_failure(username)
        audit("login_failed", username, client_id, locked=bool(lock))
        if lock:
            oauth_error("access_denied", f"로그인 {settings.login_max_fails}회 실패로 {lock // 60}분간 잠겼습니다", 429, {"Retry-After": str(lock)})
        oauth_error("access_denied", "아이디 또는 비밀번호가 올바르지 않습니다", 401)
    FAILS.pop(username, None)
    if user["role"] not in client["roles"]:   # 고객은 고객 앱으로만, 임직원은 임직원 콘솔로만
        audit("login_wrong_entry", username, client_id)
        oauth_error("access_denied", "이 로그인 창에서는 쓸 수 없는 계정입니다 — " +
                    ("임직원은 임직원 출입 화면을 이용하세요" if client_id == APP_CLIENT else "고객은 고객 로그인을 이용하세요"), 403)
    requested = set(scope.split()) or set(DEFAULT_SCOPE[user["role"]])
    allowed = SCOPE_CEILING[user["role"]]
    if not requested <= allowed:
        oauth_error("invalid_scope", f"역할에 허용되지 않은 scope: {' '.join(sorted(requested - allowed))}")
    stepped = sorted(requested & STEP_UP)
    audit("step_up" if stepped else "login", username, client_id, **({"scope": " ".join(stepped)} if stepped else {}))
    code = secrets.token_urlsafe(24)
    CODES[code] = {"client_id": client_id, "redirect_uri": redirect_uri, "challenge": code_challenge, "nonce": nonce,
                   "scope": " ".join(sorted(requested)), "user": user, "exp": time.time() + CODE_TTL}
    return RedirectResponse(f"{redirect_uri}?{urlencode({'code': code, 'state': state})}", status_code=302)


def _sign(claims: dict) -> str:
    return jwt.encode(claims, PRIVATE_KEY, algorithm="RS256", headers={"kid": KID})


def issue_token(user: dict, client_id: str, scope: str, aud: str = RESOURCE, ttl: int = TOKEN_TTL, **extra) -> str:
    now = int(time.time())
    claims = {"iss": ISSUER, "sub": user["username"], **{k: user[k] for k in ATTRS if k in user},
              "client_id": client_id, "scope": scope, "aud": aud, "iat": now, "exp": now + ttl, "jti": secrets.token_hex(8)}
    return _sign(claims | extra)


def issue_id_token(user: dict, client_id: str, nonce: str) -> str:
    now = int(time.time())
    return _sign({"iss": ISSUER, "sub": user["username"], "aud": client_id, "nonce": nonce, "name": user["name"],
                  "role": user["role"], "iat": now, "auth_time": now, "exp": now + ID_TTL})


def _client_ok(client_id: str, client_secret: str) -> dict:
    svc = SERVICES.get(client_id)
    if not svc or not hmac.compare_digest(svc["secret"], _h(client_secret)):
        oauth_error("invalid_client", "클라이언트 인증 실패", 401)
    return svc


def _decode_subject(token: str) -> dict:
    try:
        return jwt.decode(token, PUBLIC_KEY, algorithms=["RS256"], audience=RESOURCE, issuer=ISSUER)
    except jwt.InvalidTokenError as e:
        oauth_error("invalid_grant", f"subject_token 검증 실패: {type(e).__name__}")


@app.post("/token")
def token(grant_type: str = Form(), code: str = Form(""), redirect_uri: str = Form(""), client_id: str = Form(""),
          code_verifier: str = Form(""), resource: str = Form(""), client_secret: str = Form(""), scope: str = Form(""),
          subject_token: str = Form(""), audience: str = Form(""), approval: str = Form(""), consent: str = Form("")) -> dict:
    if grant_type == "authorization_code":
        if resource and resource != RESOURCE:
            oauth_error("invalid_target", f"등록되지 않은 리소스: {resource}")
        info = CODES.pop(code, None)   # 꺼내는 순간 삭제 — 1회용
        if not info or info["exp"] < time.time():
            oauth_error("invalid_grant", "없거나 만료되었거나 이미 사용된 코드")
        if info["client_id"] != client_id or info["redirect_uri"] != redirect_uri:
            oauth_error("invalid_grant", "client_id 또는 redirect_uri 불일치")
        if not pkce.verify(code_verifier, info["challenge"]):
            oauth_error("invalid_grant", "PKCE 검증 실패")
        ttl = STEPUP_TTL if set(info["scope"].split()) & STEP_UP else TOKEN_TTL   # 권한 상승 토큰은 짧게
        out = {"access_token": issue_token(info["user"], client_id, info["scope"], ttl=ttl), "token_type": "Bearer",
               "expires_in": ttl, "scope": info["scope"]}
        if "openid" in info["scope"].split():
            out["id_token"] = issue_id_token(info["user"], client_id, info["nonce"])
        return out

    if grant_type == "client_credentials":
        svc = _client_ok(client_id, client_secret)
        requested = set(scope.split()) or svc["scopes"]
        if not requested <= svc["scopes"]:
            oauth_error("invalid_scope", f"서비스에 허용되지 않은 scope: {' '.join(sorted(requested - svc['scopes']))}")
        user = {"username": f"svc:{client_id}", "name": "검증 작업자", "role": "service"}
        return {"access_token": issue_token(user, client_id, " ".join(sorted(requested))), "token_type": "Bearer",
                "expires_in": TOKEN_TTL, "scope": " ".join(sorted(requested))}

    if grant_type == "urn:ietf:params:oauth:grant-type:token-exchange":
        _client_ok(client_id, client_secret)              # 교환은 등록된 서버(API)만 요청할 수 있다
        if audience != GATEWAY:
            oauth_error("invalid_target", f"교환 대상이 아닌 audience: {audience}")
        sub = _decode_subject(subject_token)
        role = sub.get("role", "")
        requested = set(scope.split())
        user = {"username": sub["sub"], **{k: sub[k] for k in ATTRS if k in sub}}
        act = {"sub": client_id}                          # 누가 대신 요청했나(actor) — 감사 로그에 남는다
        if requested in ({"commerce:publish"}, {"commerce:deal"}):          # 사람 승인 토큰
            kind = "publish" if requested == {"commerce:publish"} else "deal"
            try:
                appr = json.loads(approval)
                assert appr["run_id"] and len(appr["report_hash"]) == 64
            except Exception:
                oauth_error("invalid_request", "승인 정보(run_id·report_hash)가 필요합니다")
            if kind == "publish":
                need = APPROVAL_ROLES.get(role)
                if not need or need not in sub.get("scope", "").split():
                    oauth_error("invalid_scope", "검증서 발행 승인 권한이 없는 사용자입니다")
                bound = {"run_id": appr["run_id"], "report_hash": appr["report_hash"]}
            else:
                if role != "customer" or "deal:approve" not in sub.get("scope", "").split():
                    oauth_error("invalid_scope", "거래 승인은 고객 본인만 할 수 있습니다")
                try:
                    bound = {k: appr[k] for k in ("run_id", "report_hash", "vid", "amount", "price")}
                except KeyError:
                    oauth_error("invalid_request", "거래 승인 정보(vid·amount·price)가 필요합니다")
                bound["customer_id"] = sub.get("customer_id", "")
            scope_s = next(iter(requested))
            tok = issue_token(user, client_id, scope_s, aud=GATEWAY, ttl=APPROVAL_TTL, act=act,
                              approval=bound | {"kind": kind, "by": sub["sub"], "level": role})
            return {"access_token": tok, "issued_token_type": "urn:ietf:params:oauth:token-type:access_token",
                    "token_type": "Bearer", "expires_in": APPROVAL_TTL, "scope": scope_s}
        ceiling = DELEGATION.get(role, set())
        if not requested or not requested <= ceiling:
            oauth_error("invalid_scope", f"위임할 수 없는 scope: {' '.join(sorted(requested - ceiling)) or '(없음)'}")
        extra = {}
        if consent:
            try:
                cons = set(json.loads(consent))
            except Exception:
                cons = {"?"}
            if not cons <= CONSENTS or role not in ("customer", "service"):
                oauth_error("invalid_request", "제휴 정보 제공 동의는 고객 본인(또는 고객 요청을 처리하는 작업자)만 실을 수 있습니다")
            extra["consent"] = sorted(cons)
        tok = issue_token(user, client_id, " ".join(sorted(requested)), aud=GATEWAY, ttl=AGENT_TTL, act=act, **extra)
        return {"access_token": tok, "issued_token_type": "urn:ietf:params:oauth:token-type:access_token",
                "token_type": "Bearer", "expires_in": AGENT_TTL, "scope": " ".join(sorted(requested))}

    oauth_error("unsupported_grant_type", f"지원하지 않는 grant_type: {grant_type}")


@app.get("/jwks.json")
def jwks() -> dict:
    jwk = jwt.algorithms.RSAAlgorithm.to_jwk(PUBLIC_KEY, as_dict=True) | {"kid": KID, "use": "sig", "alg": "RS256"}
    return {"keys": [jwk]}


@app.get("/health")
def health() -> dict:
    try:
        from ..buildsig import code_hash
        build = code_hash()
    except Exception:
        build = ""
    return {"status": "ok", "issuer": ISSUER, "build": build}


def principal(username: str, scope: str = ""):
    from ..domain import Principal
    u = USERS[username]
    return Principal(username, u["name"], u["role"], u.get("customer_id", ""), frozenset(scope.split()))
