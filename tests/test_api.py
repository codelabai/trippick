"""리소스 API — 공개 패키지·인증 실패·PRM·step-up·고객 흐름·검증 라인 범위·상담·운영·SSE·웹훅. (Day006~016, Day107)"""
import json


def test_public_listing_and_overview(client):
    r = client.get("/listings").json()
    assert len(r["items"]) == 20 and "description" not in r["items"][0]
    d = client.get("/listings/TP-1012").json()
    assert d["inspection_summary"]["exists"] and d["recalls"][0]["recall"] == "TA-2026-032"
    assert client.get("/public/overview").json()["mcp_servers"] == 7


def test_auth_failures_and_prm(client, auth):
    r = client.get("/me")
    assert r.status_code == 401 and "resource_metadata=" in r.headers["www-authenticate"]
    assert client.get("/.well-known/oauth-protected-resource").json()["authorization_servers"]
    r = client.get("/audit", headers=auth("park.qa"))
    assert r.status_code == 403 and 'scope="' in r.headers["www-authenticate"] and "audit:read" in r.headers["www-authenticate"]
    assert client.get("/audit", headers=auth("park.qa", "openid report:read verdict:review audit:approve audit:read")).status_code == 200
    assert client.post("/ops/a2a/fault", json={"partner": "yeoyucapital", "mode": "slow"}, headers=auth("choi.ops")).status_code == 403


def test_customer_flow_via_api(client, auth):
    h = auth("eungyeol")
    r = client.post("/verdicts", json={"vid": "TP-1005", "consents": ["insurance"]}, headers=h)
    assert r.status_code == 200 and r.json()["status"] == "pending_appraiser"
    rid = r.json()["run_id"]
    assert client.post("/verdicts", json={"vid": "TP-1011"}, headers=auth("hong.plan")).status_code == 403
    d = client.post(f"/runs/{rid}/decision", json={"action": "approve"}, headers=auth("hong.plan"))
    assert d.status_code == 200 and d.json()["status"] == "published"
    reps = client.get("/my/reports", headers=h).json()["reports"]
    assert any(x["run_id"] == rid and x["awaiting"] for x in reps)
    assert all(x["customer_id"] == "C101" for x in client.get("/my/reports", headers=auth("gaon")).json()["reports"])
    sharing = client.get("/my/sharing", headers=h).json()["items"]
    assert sharing[0]["provider"] == "안심여행보험" and "age_band" in sharing[0]["fields"] and "name" not in sharing[0]["fields"]
    r = client.post(f"/runs/{rid}/deal", json={"action": "reserve"}, headers=h)
    assert r.json()["status"] == "reserved"


def test_duplicate_open_verdict_is_blocked_until_customer_decides(client, auth):
    h = auth("gaon")
    r = client.post("/verdicts", json={"vid": "TP-1013", "consents": []}, headers=h)
    assert r.status_code == 200 and r.json()["status"] == "pending_appraiser"
    rid = r.json()["run_id"]

    dup = client.post("/verdicts", json={"vid": "TP-1013", "consents": []}, headers=h)
    assert dup.status_code == 409 and "이미" in dup.json()["detail"]
    mine = client.get("/my/runs", headers=h).json()["runs"]
    assert next(x for x in mine if x["run_id"] == rid)["open"]

    d = client.post(f"/runs/{rid}/decision", json={"action": "approve"}, headers=auth("kim.plan"))
    assert d.status_code == 200 and d.json()["status"] == "published"
    assert client.post("/verdicts", json={"vid": "TP-1013", "consents": []}, headers=h).status_code == 409

    done = client.post(f"/runs/{rid}/deal", json={"action": "decline"}, headers=h)
    assert done.status_code == 200 and done.json()["status"] == "declined"
    mine = client.get("/my/runs", headers=h).json()["runs"]
    assert not next(x for x in mine if x["run_id"] == rid)["open"]
    again = client.post("/verdicts", json={"vid": "TP-1013", "consents": []}, headers=h)
    assert again.status_code == 200 and again.json()["run_id"] != rid


def test_inspection_line_scoped_by_branch(client, auth):
    client.post("/verdicts", json={"vid": "TP-1012", "consents": []}, headers=auth("gaon"))
    kim = {r["vid"] for r in client.get("/runs", headers=auth("kim.plan")).json()["runs"]}
    hong = {r["vid"] for r in client.get("/runs", headers=auth("hong.plan")).json()["runs"]}
    assert "TP-1012" in kim and "TP-1012" not in hong and not (kim & hong)
    rid = next(r["run_id"] for r in client.get("/runs", headers=auth("kim.plan")).json()["runs"] if r["vid"] == "TP-1012")
    assert client.get(f"/runs/{rid}", headers=auth("hong.plan")).status_code == 404          # 다른 지점 실행은 '없음'
    assert client.get(f"/runs/{rid}/trace", headers=auth("kim.plan")).json()["tree"]
    assert client.get("/runs", headers=auth("gaon")).status_code == 403


def test_counselor_tickets(client, auth):
    client.post("/chat", json={"question": "상담원 연결해 주세요"}, headers=auth("haram"))
    t = client.get("/tickets", headers=auth("lee.cs")).json()["tickets"]
    assert t and t[0]["customer"] == "배하람"
    assert client.post(f"/tickets/{t[0]['id']}/close", json={"memo": "통화 완료"}, headers=auth("lee.cs")).json()["ok"]
    assert client.get("/tickets", headers=auth("kim.plan")).status_code == 403


def test_ops_endpoints(client, auth):
    h = auth("choi.ops")
    o = client.get("/ops/overview", headers=h).json()
    assert set(o["a2a"]) == {"yeoyucapital", "ansiminsurance"}
    a = client.get("/ops/a2a", headers=h).json()["partners"]
    assert a["yeoyucapital"]["card"]["provider"] == "여유캐피탈" and a["ansiminsurance"]["trust"]["consent"] == "insurance"
    g = client.get("/ops/gateway", headers=h).json()
    assert len(g["registry"]) == 22 and all(x["status"] == "trusted" for x in g["attestation"].values())
    kg = client.post("/ops/kg", json={"question": "여행 경보 미조치 패키지 알려줘"}, headers=h).json()
    assert len(kg["results"][0]["rows"]) == 8 and kg["dot"].startswith("digraph")
    lk = client.get("/ops/lake", headers=h).json()
    assert lk["max_class"] == "internal" and not any(d["class"] == "restricted" for d in lk["documents"])
    admin = auth("choi.ops", "openid report:read ops:read run:create lake:read ops:admin")
    assert client.post("/ops/commerce/fault", json={"mode": "price_change", "vid": "TP-1005"}, headers=admin).json()["price_override"] == {"TP-1005": 159}
    client.post("/ops/commerce/fault", json={"mode": "none"}, headers=admin)
    assert client.post("/ops/a2a/fault", json={"partner": "ansiminsurance", "mode": "slow"}, headers=admin).json()["faults"]["mode"] == "slow"


def test_sse_stream(client, auth):
    with client.stream("POST", "/verdicts/stream", json={"vid": "TP-1005", "consents": ["loan"]}, headers=auth("haram")) as r:
        events = [json.loads(line[6:]) for line in r.iter_lines() if line.startswith("data: ")]
    nodes = [e["node"] for e in events if e["event"] == "node"]
    assert {"plan", "inspector", "historian", "appraiser", "partner", "judge", "writer", "critic"} <= set(nodes)
    assert events[-1]["event"] == "done" and events[-1]["verdict"] == "여행 추천"


def test_webhook_signature(client):
    body = json.dumps({"id": "t9", "status": {"state": "completed"}, "artifacts": []}).encode()
    assert client.post("/a2a/webhook", content=body, headers={"X-A2A-Signature": "0" * 64, "X-A2A-Partner": "yeoyucapital"}).status_code == 401

def test_demo_reset(client, auth):
    """데모 초기화(보관 방식): 진행 중 검증을 보관하고 환불한 뒤 밤사이 요청을 다시 처리한다 — 운영자 step-up(ops:admin) 필요."""
    gaon = auth("gaon", "openid report:read verdict:request chat:ask deal:approve")
    r = client.post("/verdicts", json={"vid": "TP-1007", "consents": []}, headers=gaon)
    assert r.status_code == 200
    plain = auth("choi.ops")  # ops:admin 없음 — step-up 전
    assert client.post("/ops/demo/reset", headers=plain).status_code == 403
    admin = auth("choi.ops", "openid report:read ops:read run:create lake:read ops:admin")
    r = client.post("/ops/demo/reset", headers=admin)
    assert r.status_code == 200 and len(r.json()["jobs"]) == 3
    assert r.json()["archived"]["archived"] >= 1  # 지우지 않고 보관
    mine = client.get("/my/runs", headers=gaon).json()["runs"]
    assert all(x["status"] != "archived" for x in mine)  # 고객 화면에 보관분은 보이지 않는다
    assert any(x["vid"] == "TP-1012" for x in mine)      # 다시 처리된 밤사이 요청 검증은 보인다
    r2 = client.post("/verdicts", json={"vid": "TP-1007", "consents": []}, headers=gaon)
    assert r2.status_code == 200  # 보관된 뒤에는 같은 패키지도 다시 검증을 받을 수 있다

