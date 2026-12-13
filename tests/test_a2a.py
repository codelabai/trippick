"""A2A — 제휴사 2곳: 서명 카드·버전 협상·최소 전송·전달 3방식·재시도·서킷·웹훅·테넌트 격리. (Day072~077)"""
import hashlib
import hmac
import json

from fastapi.testclient import TestClient

from app.a2a import client as C
from app.a2a.card import negotiate, sign_card, verify_card
from app.a2a.partners import APPS, PARTNERS

LOAN = {"price_manwon": 1010, "down_payment_manwon": 200, "term_months": 48, "credit_band": "4~6등급", "customer_name": "문가온"}


def quick(pid):
    return C.A2AClient(pid, sleep=lambda s: None)


def test_three_delivery_modes():
    for mode in ("stream", "poll"):
        r = quick("yeoyucapital").delegate("loan_quote", LOAN, "ctx", mode)
        assert r["status"] == "completed" and r["quote"]["apr"] == 8.9 and r["quote"]["monthly_won"] == 201184
    r = quick("ansiminsurance").delegate("insurance_quote", {"model": "타이베이 미식 3일", "segment": "도시 미식", "year": 2027, "age_band": "20대",
                                                            "travel_band": "3년 미만"}, "ctx")
    assert r["status"] == "completed" and r["quote"]["annual_won"] == 36000


def test_minimization_drops_fields_outside_contract():
    r = quick("yeoyucapital").delegate("loan_quote", LOAN | {"phone": "010-1"}, "ctx")
    assert r["sent_fields"] == ["credit_band", "down_payment_manwon", "price_manwon", "term_months"]
    assert r["dropped_fields"] == ["customer_name", "phone"]


def test_partner_also_rejects_extra_fields():
    """받는 쪽도 최소 수집을 지킨다: 계약 밖 필드가 오면 작업을 거절한다."""
    http = TestClient(APPS["yeoyucapital"])
    body = {"jsonrpc": "2.0", "id": "1", "method": "message/send",
            "params": {"message": {"parts": [{"kind": "data", "data": LOAN}]}, "configuration": {"blocking": True}}}
    r = http.post("/a2a", json=body, headers={"X-API-Key": PARTNERS["yeoyucapital"]["tenant_key"]}).json()
    assert r["result"]["status"]["state"] == "rejected" and "customer_name" in r["result"]["status"]["message"]


def test_card_signature_tamper_and_cross_partner_key():
    for mode, why in (("tampered_card", "내용 변조"), ("bad_card", "서명 없음")):
        APPS["ansiminsurance"].state.faults["mode"] = mode
        r = quick("ansiminsurance").delegate("insurance_quote", {"model": "m"}, "ctx")
        assert r["status"] == "rejected" and why in r["error"] and r["attempts"] == 1
    APPS["ansiminsurance"].state.faults["mode"] = "none"
    card = TestClient(APPS["yeoyucapital"]).get("/.well-known/agent-card.json").json()
    ok, why = verify_card(card, {"yeoyucapital-2027": C.TRUSTED_KEYS["ansiminsurance-2027"]})   # 다른 회사 키로는 통과 못 함
    assert not ok
    from app.a2a.card import derive_key
    forged = sign_card({k: v for k, v in card.items() if k != "signatures"}, derive_key("attacker"), "yeoyucapital-2027")
    assert verify_card(forged, C.TRUSTED_KEYS)[1] == "서명 검증 실패"
    assert negotiate(["1.0", "0.3"], ["0.3"]) == "0.3" and negotiate(["1.0"], ["0.2"]) is None


def test_retry_then_circuit_breaker_per_partner():
    APPS["yeoyucapital"].state.faults["mode"] = "error503"
    r = quick("yeoyucapital").delegate("loan_quote", LOAN, "ctx")
    assert r["status"] == "failed" and r["attempts"] == 3 and r["waits"] == [0.2, 0.4]
    quick("yeoyucapital").delegate("loan_quote", LOAN, "ctx")
    quick("yeoyucapital").delegate("loan_quote", LOAN, "ctx")
    assert C.BREAKERS["yeoyucapital"].state() == "open"
    assert quick("yeoyucapital").delegate("loan_quote", LOAN, "ctx")["status"] == "circuit_open"
    assert C.BREAKERS["ansiminsurance"].state() == "closed"                       # 한 회사 장애가 다른 회사를 막지 않는다
    b = C.CircuitBreaker(threshold=1, cooldown=10)
    b.failure(now=100)
    assert b.state(now=105) == "open" and b.state(now=111) == "half_open"


def test_webhook_hmac_and_tenant_isolation():
    body = {"id": "t1", "status": {"state": "completed"}, "artifacts": []}
    raw = json.dumps(body, sort_keys=True, ensure_ascii=False).encode()
    sig = hmac.new(b"whsec-trippick-yc", raw, hashlib.sha256).hexdigest()
    assert C.verify_webhook(raw, sig, "yeoyucapital") and not C.verify_webhook(raw, sig, "ansiminsurance")
    assert not C.verify_webhook(raw, "0" * 64, "yeoyucapital")
    http = TestClient(APPS["yeoyucapital"])
    t = http.post("/a2a", json={"jsonrpc": "2.0", "id": "1", "method": "message/send", "params": {"message": {"parts": [
        {"kind": "data", "data": {k: v for k, v in LOAN.items() if k != "customer_name"}}]}}},
        headers={"X-API-Key": PARTNERS["yeoyucapital"]["tenant_key"]}).json()["result"]
    other = http.post("/a2a", json={"jsonrpc": "2.0", "id": "2", "method": "tasks/get", "params": {"id": t["id"]}},
                      headers={"X-API-Key": "yeoyucapital-live-other-0000"})
    assert other.status_code == 404                                              # 다른 테넌트의 task 는 '없음'
    assert http.post("/a2a", json={}, headers={"X-API-Key": "wrong"}).status_code == 401
