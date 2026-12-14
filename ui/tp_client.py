"""화면 ↔ API 공용: 세션 상태, API 호출, OAuth 2.1 + PKCE + OIDC 클라이언트. (Day009·010 클라이언트, Day016 step-up)"""
from __future__ import annotations

import os
import secrets

import httpx
import streamlit as st

API = os.getenv("API_URL", "http://127.0.0.1:8050")      # localhost 는 Windows 에서 IPv6 시도로 지연된다
AS_URL = os.getenv("AS_URL", "http://127.0.0.1:8051")
CAPITAL_URL = os.getenv("CAPITAL_URL", "http://127.0.0.1:8052")
INSURANCE_URL = os.getenv("INSURANCE_URL", "http://127.0.0.1:8053")
REDIRECT_URI = "http://localhost:8501/callback"
CLIENT_ID = "trippick-web"
RESOURCE = os.getenv("RESOURCE_URI", "https://trippick.trippick.local/api")
LOGIN_SCOPE = {"customer": "openid report:read verdict:request chat:ask deal:approve",
               "appraiser": "openid report:read verdict:review verdict:sign",
               "auditor": "openid report:read verdict:review audit:approve",
               "counselor": "openid report:read consult:read consult:write",
               "ops": "openid report:read ops:read run:create lake:read"}
STEP_UP = {"ops": "ops:admin", "auditor": "audit:read"}
HOME = {"customer": "browse", "appraiser": "line", "auditor": "auditq", "counselor": "tickets", "ops": "ops"}

ss = st.session_state
DEFAULTS = {"token": None, "user": None, "oauth": None, "chat": [], "sel": None, "flash": None,
            "page": "landing", "vid": None, "rid": None, "signup_done": None, "need_stepup": False, "pref": None}


def init_state() -> None:
    """세션마다 기본값을 채운다. 이 모듈은 프로세스당 한 번만 import 되므로 import 시점이 아니라 매 실행마다 불러야 한다
    (그렇지 않으면 두 번째 브라우저 세션부터 session_state 키가 없다)."""
    for k, v in DEFAULTS.items():
        if k not in ss:
            ss[k] = list(v) if isinstance(v, list) else v


init_state()


def api(method: str, path: str, **kw) -> httpx.Response:
    headers = {"Authorization": f"Bearer {ss.token}"} if ss.token else {}
    return httpx.request(method, f"{API}{path}", headers=headers, timeout=120, **kw)


def get(path: str, default=None):
    try:
        r = api("GET", path)
        return r.json() if r.status_code == 200 else default
    except httpx.HTTPError:
        return default


def public(path: str, default=None):
    try:
        return httpx.get(f"{API}{path}", timeout=5).json()
    except (httpx.HTTPError, ValueError):
        return default


def signup(payload: dict) -> tuple[bool, str]:
    """회원가입 — API 의 /public/signup. 성공하면 (True, customer_id)."""
    try:
        r = httpx.post(f"{API}/public/signup", json=payload, timeout=10)
    except httpx.HTTPError as e:
        return False, f"서버에 연결할 수 없습니다 — {e}"
    if r.status_code == 200:
        return True, r.json()["customer_id"]
    detail = r.json().get("detail", "가입에 실패했습니다")
    if isinstance(detail, list):
        detail = detail[0].get("msg", "입력값을 확인해 주세요")
    return False, str(detail)


def oauth_login(username: str, password: str, scope: str) -> dict:
    """인가 코드 + PKCE(S256) + state + nonce, id_token 서명·aud·nonce 검증. 단계를 기록해 화면에 보여 준다.

    데모 단순화: 운영에서는 브라우저가 인가 서버 로그인 페이지로 이동한다. Streamlit Cloud 는 외부 포트가 하나라 화면 서버가 사용자 에이전트를 겸한다.
    """
    import jwt as pyjwt

    from app.security.oidc import validate_id_token
    from app.security.pkce import make_challenge, make_verifier
    verifier, state, nonce = make_verifier(), secrets.token_urlsafe(12), secrets.token_urlsafe(12)
    challenge = make_challenge(verifier)
    steps = [("PKCE", f"verifier → challenge(S256) {challenge[:14]}…")]
    r = httpx.post(f"{AS_URL}/authorize", follow_redirects=False, timeout=10, data={
        "response_type": "code", "client_id": CLIENT_ID, "redirect_uri": REDIRECT_URI, "code_challenge": challenge,
        "code_challenge_method": "S256", "state": state, "nonce": nonce, "scope": scope, "resource": RESOURCE,
        "username": username, "password": password})
    if r.status_code != 302:
        d = r.json().get("detail", {})
        raise PermissionError(f"{d.get('error')}: {d.get('error_description')}" if isinstance(d, dict) else str(d))
    loc = httpx.URL(r.headers["location"])
    if loc.params.get("state") != state:
        raise PermissionError("state 불일치 — CSRF 가능성으로 중단")
    code = loc.params["code"]
    steps.append(("인가 코드", f"{code[:10]}… (1회용 · 60초)"))
    r = httpx.post(f"{AS_URL}/token", timeout=10, data={"grant_type": "authorization_code", "code": code, "redirect_uri": REDIRECT_URI,
                                                        "client_id": CLIENT_ID, "code_verifier": verifier, "resource": RESOURCE})
    if r.status_code != 200:
        raise PermissionError(f"토큰 교환 실패: {r.json().get('detail')}")
    data = r.json()
    access = pyjwt.decode(data["access_token"], options={"verify_signature": False})
    steps.append(("access_token", f"RS256 · aud={access['aud']} · role={access.get('role')}"))
    jwks = httpx.get(f"{AS_URL}/jwks.json", timeout=10).json()
    idc = validate_id_token(data["id_token"], jwks, access["iss"], CLIENT_ID, nonce)
    steps.append(("id_token", f"서명·iss·aud·exp·nonce 검증 → {idc['name']}"))
    return {"token": data["access_token"], "steps": steps, "scope": data["scope"],
            "user": {"username": idc["sub"], "name": idc["name"], "role": access.get("role"), "customer_id": access.get("customer_id", ""),
                     "title": access.get("title", "")}}


def do_login(username: str, role: str, extra: str = "", password: str = "demo1234") -> bool:
    try:
        res = oauth_login(username, password, (LOGIN_SCOPE[role] + " " + extra).strip())
    except (PermissionError, httpx.HTTPError) as e:
        st.error(f"로그인 실패 — {e}")
        return False
    ss.token, ss.user, ss.oauth = res["token"], res["user"], {"steps": res["steps"], "scope": res["scope"]}
    ss.page = HOME[role]
    return True


def step_up() -> None:
    role, page = ss.user["role"], ss.page
    if do_login(ss.user["username"], role, STEP_UP.get(role, "")):
        ss.page, ss.need_stepup = page, False      # 권한만 올리고 보던 화면에 머문다
        ss.flash = f"권한 상승 완료 — {STEP_UP.get(role)} 이(가) 담긴 새 토큰을 받았습니다(step-up)"
        st.rerun()


def logout() -> None:
    for k in ("token", "user", "oauth", "sel", "flash", "vid", "rid"):
        ss[k] = None
    ss.page, ss.chat, ss.need_stepup = "landing", [], False
    st.rerun()


def go(page: str, **kw) -> None:
    """화면 이동 — 세션 값을 바꾸고 다시 그린다(HTML 앵커는 Streamlit 액션을 부를 수 없으므로 이동은 전부 버튼으로)."""
    ss.page = page
    for k, v in kw.items():
        ss[k] = v
    st.rerun()
