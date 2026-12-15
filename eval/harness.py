"""평가용 실행 환경: 기준일 고정 데이터 + 임시 상태 폴더 + 프로세스 내 인가 서버·제휴사 에이전트 2곳.

평가는 실제 서비스와 같은 코드 경로(토큰 교환 → Gateway → MCP → A2A → LangGraph)를 돈다.
다른 점은 HTTP 대신 같은 프로세스 안의 앱(TestClient)으로 연결한다는 것뿐이다.
"""
from __future__ import annotations

import os
import tempfile

os.environ.setdefault("TRIP_TODAY", "2027-06-22")
os.environ["TRIP_WORKER"] = "0"
if not os.environ.get("TRIP_STATE_DIR"):
    os.environ["TRIP_STATE_DIR"] = tempfile.mkdtemp(prefix="trippick-eval-")


def wire() -> None:
    import jwt
    from fastapi.testclient import TestClient
    from jwt import PyJWK

    from app.a2a import client as a2a_client
    from app.a2a.partners import APPS
    from app.security import aserver
    from app.security.tokens import inject_test_keys, use_as_client
    jwk = jwt.algorithms.RSAAlgorithm.to_jwk(aserver.PUBLIC_KEY, as_dict=True) | {"kid": aserver.KID, "use": "sig", "alg": "RS256"}
    inject_test_keys({aserver.KID: PyJWK.from_dict(jwk)})
    use_as_client(TestClient(aserver.app))
    for pid, app in APPS.items():
        a2a_client.TRANSPORT[pid] = (TestClient(app, base_url="http://testserver"), "http://testserver")


SCOPES = {"customer": "openid report:read verdict:request chat:ask deal:approve",
          "appraiser": "openid report:read verdict:review verdict:sign",
          "auditor": "openid report:read verdict:review audit:approve",
          "counselor": "openid report:read consult:read consult:write",
          "ops": "openid report:read ops:read run:create lake:read"}


def who(username: str, scope: str | None = None):
    from app.security import aserver
    from app.security.clients import client_for
    from app.security.tokens import verify
    if username == "svc":
        t = aserver.issue_token({"username": "svc:trippick-worker", "name": "판정 작업자", "role": "service"}, "trippick-worker", "ops:read run:create")
    else:
        u = aserver.USERS[username]
        t = aserver.issue_token({"username": username, **u}, client_for(u["role"]), scope or SCOPES[u["role"]])
    p, _ = verify(t)
    return p, t
