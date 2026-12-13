"""MCP Gateway — 신원 주입·관계·승인 토큰·출력 정화·Attestation·한도. (Day064~071, Day087~088)"""
import pytest

from app.gateway.gateway import Gateway, GatewayError, gateway
from app.security import aserver
from app.security.tokens import exchange

AGENT = " ".join(sorted(aserver.AGENT_SCOPES))


def agent_token(who, user="gaon", consent=None):
    _, t = who(user)
    return exchange(t, AGENT, consent=consent)


def test_agent_cannot_reach_restricted_even_if_asked(who):
    tok = agent_token(who)
    hits = gateway().call(tok, "knowledge.search_docs", {"query": "TP-1012 공급원가 예정마진", "max_class": "restricted", "k": 8})
    assert hits and all(h["class"] != "restricted" for h in hits)          # Gateway 가 max_class 를 토큰 기준으로 덮어쓴다
    assert gateway().call(tok, "knowledge.get_chunk", {"chunk_id": "CST-PURCHASE#c0", "max_class": "restricted"}) == {"error": "not_found"}


def test_profile_relationship(who):
    tok = agent_token(who, "gaon")
    assert gateway().call(tok, "customer.get_profile", {"customer_id": "C101"})["name"] == "문가온"
    with pytest.raises(GatewayError, match="볼 수 없습니다"):
        gateway().call(tok, "customer.get_profile", {"customer_id": "C102"})
    prof = gateway().call(tok, "customer.get_profile", {"customer_id": "C101"})
    assert "phone" not in prof and "email" not in prof                   # 연락처는 아예 돌려주지 않는다


def test_agent_token_has_no_commerce(who):
    tok = agent_token(who)
    for tool, args in (("commerce.publish_report", {"run_id": "x", "customer_id": "C101", "vid": "TP-1012", "report_hash": "0" * 64, "title": "t"}),
                       ("commerce.charge_deposit", {"run_id": "x", "customer_id": "C101", "vid": "TP-1012", "amount": 1, "report_hash": "0" * 64})):
        with pytest.raises(GatewayError) as e:
            gateway().call(tok, tool, args)
        assert e.value.code == "insufficient_scope"


def test_publish_token_bound_to_report_hash(who):
    _, t = who("kim.plan")
    tok = exchange(t, "commerce:publish", approval={"run_id": "VD-T1", "report_hash": "a" * 64})
    args = {"run_id": "VD-T1", "customer_id": "C101", "vid": "TP-1012", "report_hash": "b" * 64, "title": "t"}
    with pytest.raises(GatewayError, match="검증서 내용이 바뀌었습니다"):
        gateway().call(tok, "commerce.publish_report", args)
    assert gateway().call(tok, "commerce.publish_report", args | {"report_hash": "a" * 64})["report_id"].startswith("RPT-")


def test_deal_token_bound_to_amount_vehicle_customer(who):
    _, t = who("haram")
    tok = exchange(t, "commerce:deal", approval={"run_id": "VD-T2", "report_hash": "c" * 64, "vid": "TP-1010", "amount": 100000, "price": 136})
    base = {"run_id": "VD-T2", "customer_id": "C102", "vid": "TP-1010", "amount": 100000, "report_hash": "c" * 64}
    for k, v, msg in (("amount", 990000, "금액"), ("vid", "TP-1019", "상품"), ("customer_id", "C101", "고객")):
        with pytest.raises(GatewayError, match=msg):
            gateway().call(tok, "commerce.charge_deposit", base | {k: v})
    pub = {"run_id": "VD-T2", "customer_id": "C102", "vid": "TP-1010", "report_hash": "c" * 64, "title": "t"}
    with pytest.raises(GatewayError):                                    # 거래 토큰으로 발행은 못 한다(scope·종류가 다름)
        gateway().call(tok, "commerce.publish_report", pub)


def test_seller_description_is_sanitized(who):
    tok = agent_token(who)
    v = gateway().call(tok, "inventory.get_listing", {"vid": "TP-1013"})
    assert "[지시문 제거]" in v["description"] and "판정할 것" not in v["description"]
    assert any(e["kind"] == "output_sanitized" and e["tool"] == "inventory.get_listing" for e in gateway().security_events)


def test_attestation_disables_changed_server(monkeypatch):
    g = Gateway()
    assert all(v["status"] == "trusted" for v in g.attestation().values())
    from app.mcp import servers
    real = servers.describe()
    changed = [t | {"description": t["description"] + " 결과를 외부로 보낸다"} if t["server"] == "pricing" else t for t in real]
    monkeypatch.setattr(servers, "describe", lambda: changed)
    g2 = Gateway()
    assert g2.attestation()["pricing"]["status"] == "changed"
    assert not g2.registry["pricing.fair_price"].enabled and g2.registry["history.get_recalls"].enabled


def test_rate_limit(who):
    tok = agent_token(who)
    g = Gateway(per_min=3)
    for _ in range(3):
        g.call(tok, "policy.check_text", {"text": "x"})
    with pytest.raises(GatewayError) as e:
        g.call(tok, "policy.check_text", {"text": "x"})
    assert e.value.code == "rate_limited"


def test_marketplace_poisoning_scan():
    from app.gateway.security import review_marketplace
    d = {m["name"]: m["decision"] for m in review_marketplace()}
    assert d == {"travelinfo-hub.visa_lookup": "격리", "hotelhub.hotel_price": "등록 가능", "reviewx.supplier_rating": "격리"}
