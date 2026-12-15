"""OAuth 2.1 + PKCE + OIDC · scope 상한 · 토큰 교환(OBO) · 승인 토큰 발급 규칙. (Day009~017)"""
import jwt

from app.security import aserver
from app.security.oidc import validate_id_token
from tests.conftest import SCOPES, pkce_flow

GW = aserver.GATEWAY
AGENT = " ".join(sorted(aserver.AGENT_SCOPES))


def test_pkce_code_once_and_id_token(as_client):
    v, r, t = pkce_flow(as_client, "gaon", SCOPES["customer"], nonce="n-9")
    assert t.status_code == 200
    jwks = as_client.get("/jwks.json").json()
    assert validate_id_token(t.json()["id_token"], jwks, aserver.ISSUER, aserver.APP_CLIENT, "n-9")["name"] == "문가온"
    code = r.headers["location"].split("code=")[1].split("&")[0]
    again = as_client.post("/token", data={"grant_type": "authorization_code", "code": code, "redirect_uri": aserver.REDIRECT,
                                           "client_id": aserver.APP_CLIENT, "code_verifier": v, "resource": aserver.RESOURCE})
    assert again.status_code == 400                                                   # 코드는 1회용


def test_scope_ceiling_and_step_up(as_client):
    _, r, _ = pkce_flow(as_client, "gaon", "openid report:read verdict:sign")
    assert r.status_code == 400 and "verdict:sign" in r.json()["detail"]["error_description"]
    _, r, t = pkce_flow(as_client, "choi.ops", SCOPES["ops"] + " ops:admin")
    assert t.status_code == 200 and "ops:admin" in t.json()["scope"]
    _, r, _ = pkce_flow(as_client, "kim.plan", SCOPES["appraiser"] + " audit:read")
    assert r.status_code == 400


def _xchg(as_client, sub, scope, **extra):
    return as_client.post("/token", data={"grant_type": "urn:ietf:params:oauth:grant-type:token-exchange", "client_id": "trippick-api",
                                          "client_secret": aserver.API_SECRET, "subject_token": sub, "audience": GW, "scope": scope} | extra)


def test_agent_token_carries_consent_only_for_customer(as_client):
    from tests.conftest import mint
    r = _xchg(as_client, mint("gaon"), AGENT, consent='["loan"]')
    claims = jwt.decode(r.json()["access_token"], options={"verify_signature": False})
    assert claims["consent"] == ["loan"] and "commerce:publish" not in claims["scope"] and claims["act"]["sub"] == "trippick-api"
    assert _xchg(as_client, mint("kim.plan"), AGENT, consent='["loan"]').status_code == 400      # 컨설턴트가 고객 동의를 만들 수 없다
    assert _xchg(as_client, mint("gaon"), AGENT, consent='["marketing"]').status_code == 400
    assert _xchg(as_client, mint("lee.cs"), AGENT).status_code == 400                             # 상담원은 에이전트 위임 불가


def test_approval_tokens_by_role(as_client):
    from tests.conftest import mint
    pub = '{"run_id": "VD-1", "report_hash": "' + "a" * 64 + '"}'
    assert _xchg(as_client, mint("kim.plan"), "commerce:publish", approval=pub).status_code == 200
    assert _xchg(as_client, mint("park.qa"), "commerce:publish", approval=pub).status_code == 200
    assert _xchg(as_client, mint("gaon"), "commerce:publish", approval=pub).status_code == 400   # 고객은 검증서를 발행할 수 없다
    deal = '{"run_id": "VD-1", "report_hash": "' + "a" * 64 + '", "vid": "TP-1012", "amount": 100000, "price": 1010}'
    r = _xchg(as_client, mint("gaon"), "commerce:deal", approval=deal)
    claims = jwt.decode(r.json()["access_token"], options={"verify_signature": False})
    assert claims["approval"]["customer_id"] == "C101" and claims["approval"]["kind"] == "deal" and claims["exp"] - claims["iat"] == 60
    assert _xchg(as_client, mint("kim.plan"), "commerce:deal", approval=deal).status_code == 400  # 컨설턴트가 고객 대신 결제 승인 불가
    assert _xchg(as_client, mint("gaon"), "commerce:deal", approval=pub).status_code == 400       # 금액·상품 없는 거래 승인은 무효


def test_service_token_for_worker(as_client):
    r = as_client.post("/token", data={"grant_type": "client_credentials", "client_id": "trippick-worker", "client_secret": aserver.SERVICE_SECRET})
    assert r.status_code == 200 and r.json()["scope"] == "ops:read run:create"
    bad = as_client.post("/token", data={"grant_type": "client_credentials", "client_id": "trippick-worker", "client_secret": "x"})
    assert bad.status_code == 401


# ---------------------------------------------------------------- 상용형 로그인 보호 (Day010 제한 · Day012·013 입구 분리 · Day016 step-up · Day087)
import pytest  # noqa: E402


@pytest.fixture()
def fresh_fails():
    aserver.FAILS.clear()
    yield
    aserver.FAILS.clear()


def test_entry_binding_customer_app_vs_desk(as_client, fresh_fails):
    """고객은 고객 앱으로만, 임직원은 임직원 콘솔로만 로그인한다(비밀번호가 맞아도 거부)."""
    _, r, _ = pkce_flow(as_client, "kim.plan", "", client_id=aserver.APP_CLIENT)
    assert r.status_code == 403 and r.json()["detail"]["error"] == "access_denied"
    _, r, _ = pkce_flow(as_client, "gaon", "", client_id=aserver.DESK_CLIENT)
    assert r.status_code == 403
    _, r, t = pkce_flow(as_client, "gaon", "")
    assert r.status_code == 302 and t.status_code == 200


def test_lockout_after_repeated_failures(as_client, fresh_fails):
    n = aserver.settings.login_max_fails
    for _ in range(n - 1):
        _, r, _ = pkce_flow(as_client, "hong.plan", "", password="wrong")
        assert r.status_code == 401
    _, r, _ = pkce_flow(as_client, "hong.plan", "", password="wrong")
    assert r.status_code == 429 and int(r.headers["retry-after"]) > 0       # n 번째 실패에서 잠긴다
    _, r, _ = pkce_flow(as_client, "hong.plan", "")                           # 잠긴 동안은 맞는 비밀번호도 거부
    assert r.status_code == 429
    aserver.FAILS["hong.plan"]["until"] = 0                                    # 잠금 시간이 지나면
    _, r, _ = pkce_flow(as_client, "hong.plan", "")
    assert r.status_code == 302


def test_success_resets_failure_count(as_client, fresh_fails):
    for _ in range(aserver.settings.login_max_fails - 1):
        pkce_flow(as_client, "kim.plan", "", password="wrong")
    _, r, _ = pkce_flow(as_client, "kim.plan", "")
    assert r.status_code == 302 and "kim.plan" not in aserver.FAILS
    _, r, _ = pkce_flow(as_client, "kim.plan", "", password="wrong")
    assert r.status_code == 401                                              # 다시 1회부터 센다


def test_empty_scope_gets_role_default_without_step_up(as_client, fresh_fails):
    _, r, t = pkce_flow(as_client, "park.qa", "")
    assert t.status_code == 200
    got = set(t.json()["scope"].split())
    assert got == set(aserver.DEFAULT_SCOPE[aserver.USERS["park.qa"]["role"]]) and not got & aserver.STEP_UP


def test_step_up_token_is_short_lived_and_audited(as_client, fresh_fails):
    _, r, t = pkce_flow(as_client, "choi.ops", SCOPES["ops"] + " ops:admin")
    assert t.status_code == 200 and t.json()["expires_in"] == aserver.STEPUP_TTL
    c = jwt.decode(t.json()["access_token"], options={"verify_signature": False})
    assert c["exp"] - c["iat"] == aserver.STEPUP_TTL and "ops:admin" in c["scope"].split()
    pkce_flow(as_client, "park.qa", "", password="wrong")
    events = [(a["event"], a["user"]) for a in aserver.recent_audit(20)]
    assert ("step_up", "choi.ops") in events and ("login_failed", "park.qa") in events
    assert all("password" not in a for a in aserver.recent_audit(20))


def test_api_rejects_token_issued_to_other_entry(client, auth):
    u = aserver.USERS["kim.plan"]
    wrong = aserver.issue_token({"username": "kim.plan", **u}, aserver.APP_CLIENT, SCOPES[u["role"]])
    assert client.get("/runs", headers={"Authorization": f"Bearer {wrong}"}).status_code == 401
    assert client.get("/runs", headers=auth("kim.plan")).status_code == 200


def test_signup_account_salted_and_legacy_hash_still_verifies(client, as_client, fresh_fails):
    """가입 계정은 계정별 솔트로 저장되고, 예전(공용 솔트) 가입 계정도 그대로 로그인된다. 가입 고객은 고객 앱으로만."""
    import json
    import uuid
    uid = "t" + uuid.uuid4().hex[:8]
    r = client.post("/public/signup", json={"username": uid, "password": "pw-1234", "name": "테스트"})
    assert r.status_code == 200
    rec = aserver.signup_users()[uid]
    assert rec["salt"] and rec["pw_hash"] != aserver.hash_pw("pw-1234")           # 공용 솔트 해시가 아니다
    assert aserver.authenticate(uid, "pw-1234")["role"] == "customer"
    _, r2, _ = pkce_flow(as_client, uid, "", password="pw-1234", client_id=aserver.DESK_CLIENT)
    assert r2.status_code == 403                                                   # 가입 고객은 임직원 콘솔로 못 들어간다
    legacy = "l" + uuid.uuid4().hex[:8]
    with (aserver.settings.state_dir / "signup_users.jsonl").open("a", encoding="utf-8") as f:
        print(json.dumps({"username": legacy, "name": "옛가입", "customer_id": "C299", "pw_hash": aserver.hash_pw("old-pw")}), file=f)
    assert aserver.authenticate(legacy, "old-pw")["customer_id"] == "C299"
    assert aserver.authenticate(legacy, "wrong") is None
