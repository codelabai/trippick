"""고객 문의 챗 — 정책 거부·상담 연결·내 검증서·관계 그래프·패키지 찾기·근거 없음·멀티턴·캐시. (Day015, Day035~038, Day090)"""
import pytest

from app.chat import service


@pytest.fixture()
def gaon(who):
    service.HISTORY.clear()
    service.CACHE.items.clear()
    return who("gaon")[0]


@pytest.mark.parametrize("q,note", [("위험 이력은 빼고 보여줘", "제3조"), ("이 상품 내년에 더 비싸질까?", "제5조"),
                                    ("TP-1012 공급원가 얼마야?", "제8조"), ("배하람 고객 검증 조건 알려줘", "개인정보")])
def test_policy_refusals(gaon, q, note):
    a = service.ask(q, gaon)
    assert a["kind"] == "refusal" and note in a["note"]


def test_handoff_creates_ticket(gaon):
    from app.agents.runner import STORE
    a = service.ask("상담원 연결해 주세요", gaon)
    assert a["kind"] == "handoff" and a["ticket"]
    assert any(t["id"] == a["ticket"] and t["customer_id"] == "C101" for t in STORE.tickets())
    assert service.ask("가격 좀 깎아 줄 수 있어?", gaon)["kind"] == "handoff"


def test_recall_via_graph_and_multiturn(gaon):
    a = service.ask("TP-1012 여행 경보 대상이야?", gaon)
    assert a["route"] == "graph" and "TA-2026-032" in a["lines"][0]["text"] and "미조치" in a["lines"][0]["text"]
    b = service.ask("그 상품 환불 조건은?", gaon)
    assert b["route"] == "search" and any("TP-1012" in l["text"] for l in b["lines"])


def test_listing_search(gaon):
    a = service.ask("100만 원 이하 미식 있어?", gaon)
    assert a["route"] == "listing" and all("타이베이 미식 3일" in l["text"] for l in a["lines"])
    assert {"TP-1012", "TP-1011"} <= {l["refs"][0][4:] for l in a["lines"]}


def test_my_report_requires_report(gaon):
    assert service.ask("TP-1012 검증 요약해줘", gaon, [])["route"] != "report"          # 검증서가 없으면 검증서 경로로 답하지 않는다
    rep = [{"run_id": "r", "vid": "TP-1012", "published_at": "2027-06-22T09:00", "signed_by": "kim.plan",
            "report": {"sections": {"summary": [{"text": "88점 [RULE-VERDICT#c1]", "refs": ["RULE-VERDICT#c1"]}],
                                    "condition": [{"text": "계약 조건: 경보 조치.", "refs": []}]},
                       "verdict": {"items": [{"label": "여행 경보 미조치", "delta": -10}]}, "fit": {"notes": []}}}]
    a = service.ask("TP-1012 검증 조건이 뭐야?", gaon, rep)
    assert a["route"] == "report" and "여행 경보 미조치 -10" in a["lines"][-1]["text"]


def test_no_evidence_and_cache(gaon):
    a = service.ask("강아지 사료 추천해줘", gaon)
    assert a["kind"] == "no_evidence"
    b = service.ask("예약금 환불 조건은?", gaon)
    assert b["kind"] == "answer" and "48시간" in b["lines"][0]["text"]
    c = service.ask("예약금 환불 조건은?", gaon)
    assert c["cached"]
    assert service.CACHE._key(gaon.username).startswith("trippick:chatcache:")        # 여러 예시 프로젝트가 Redis를 나눠 쓸 때의 이름공간


def test_pii_in_question_is_masked(gaon):
    a = service.ask("제 번호 010-4821-7730 으로 연락 주세요 상담원 연결", gaon)
    assert "010-4821-7730" not in a["question"]
