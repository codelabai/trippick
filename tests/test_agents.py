"""검증 워크플로우 — 병렬 진단·규칙 검증·critic 재작성·HITL 3종·발행·예약 saga·내구성. (Day056~063, Day102~106)"""
import json
import sqlite3

import pytest

from app.agents import runner
from app.agents import verdict as vf
from app.config import settings
from app.mcp import servers


def start(who, cid, vid, consents=None, user="svc"):
    p, t = who(user)
    return runner.start(cid, vid, p, t, consents or [], "request")


def decide(who, run_id, user, action="approve", **kw):
    p, t = who(user)
    return runner.resume(run_id, {"action": action} | kw, p, t)


def test_seeded_scenarios(who):
    a = start(who, "C101", "TP-1012", ["loan"])
    assert a["status"] == "pending_appraiser" and a["verdict"]["score"] == 88 and a["verdict"]["label"] == "조건부 추천"
    assert a["revisions"] == 1 and a["needs_audit"]                                   # 게시판 초특가 인용 → 재작성, 판독 불가 → 2차
    assert [i["code"] for i in a["issues"]] == ["OCR_UNVERIFIED"]
    b = start(who, "C102", "TP-1013", ["loan", "insurance"])
    assert b["verdict"]["score"] == 94 and b["revisions"] == 1 and not b["needs_audit"]
    first = next(h for h in b["history"] if h["stage"] == "critic")
    assert any(i["code"] == "CONTRADICTION" for i in first["issues"])                  # 공급사 '안전 완벽' 주장 대조 누락을 잡는다
    text = vf.render_text(b["draft"])
    assert "공급사 주장(안전 완벽)과 달리 감사 보고서의 공급사 위험 판정은 '경미한 운영 차질'" in text and "[지시문 제거]" not in text and "판정할 것" not in text
    c = start(who, "C103", "TP-1007", ["insurance"])
    assert c["verdict"]["label"] == "여행 비추천" and set(c["verdict"]["second_check"]) == {"여행 비추천", "중대 안전사고"}


def test_batch_request_does_not_duplicate_open_verdict(who, monkeypatch):
    existing = start(who, "C103", "TP-1010", [])
    job_key = f"{settings.today}:C103:TP-1010"
    assert not runner.STORE.job_done(job_key)
    before = [r for r in runner.STORE.list(customer_id="C103") if r["vid"] == "TP-1010"]
    monkeypatch.setattr("app.domain.data", lambda: {"requests": [{"customer_id": "C103", "vid": "TP-1010", "consents": []}]})

    assert runner.process_requests(*who("svc")) == []
    after = [r for r in runner.STORE.list(customer_id="C103") if r["vid"] == "TP-1010"]
    assert [r["run_id"] for r in after] == [r["run_id"] for r in before] and existing["run_id"] in {r["run_id"] for r in after}
    assert runner.STORE.job_done(job_key)


def test_batch_request_not_recreated_after_customer_decides(who, monkeypatch):
    """고객 결정(보류)으로 닫힌 검증도 배치가 다음 날 다시 만들지 않는다 — 요청 데이터는 매일 같은 내용으로 생성된다."""
    v = start(who, "C101", "TP-1005", [])
    v = decide(who, v["run_id"], "hong.plan")
    assert v["status"] == "published"
    v = decide(who, v["run_id"], "gaon", "decline")
    assert v["status"] == "declined"
    monkeypatch.setattr("app.domain.data", lambda: {"requests": [{"customer_id": "C101", "vid": "TP-1005", "consents": []}]})

    assert runner.process_requests(*who("svc")) == []
    runs = [r for r in runner.STORE.list(customer_id="C101") if r["vid"] == "TP-1005"]
    assert [r["run_id"] for r in runs] == [v["run_id"]]
    assert runner.STORE.job_done(f"{settings.today}:C101:TP-1005")


def test_parallel_partners_and_consent(who):
    v = start(who, "C102", "TP-1010", ["loan", "insurance"])
    assert {k: q["status"] for k, q in v["quotes"].items()} == {"loan": "completed", "insurance": "completed"}
    none = start(who, "C102", "TP-1019", [])
    assert none["quotes"] == {} and "정보 제공 미동의" in vf.render_text(none["draft"])
    shared = [s for s in runner.STORE.sharing("C102") if s["run_id"] == none["run_id"]]
    assert shared == []                                                                # 동의하지 않으면 제공 내역도 없다(보낸 적이 없으니)


def test_partner_outage_degrades_gracefully(who):
    from app.a2a.partners import APPS
    APPS["ansiminsurance"].state.faults["mode"] = "error503"
    v = start(who, "C103", "TP-1011", ["insurance"])
    assert v["quotes"]["insurance"]["status"] == "failed" and v["verdict"]["score"] == 100
    assert "안심여행보험 여행자 보험 견적은 오늘 제공되지 않았습니다" in vf.render_text(v["draft"])


def test_branch_relationship_for_signing(who):
    v = start(who, "C101", "TP-1012", ["loan"])
    with pytest.raises(runner.RunError) as e:
        decide(who, v["run_id"], "hong.plan")
    assert e.value.status == 403 and "수원 지점" in e.value.desc
    v = decide(who, v["run_id"], "kim.plan")
    assert v["status"] == "pending_audit"
    with pytest.raises(runner.RunError):
        decide(who, v["run_id"], "kim.plan")                                         # 2차는 품질감사만
    v = decide(who, v["run_id"], "park.qa")
    assert v["status"] == "published" and v["pending"]["stage"] == "customer"
    rep = runner.STORE.report_for(v["run_id"])
    assert rep["signed_by"] == "kim.plan" and rep["audited_by"] == "park.qa" and rep["report"]["report_hash"] == v["report_hash"]


def test_reserve_saga_success_and_customer_only(who):
    v = start(who, "C102", "TP-1013", ["loan"])
    v = decide(who, v["run_id"], "kim.plan")
    with pytest.raises(runner.RunError) as e:
        decide(who, v["run_id"], "gaon", "reserve")
    assert e.value.status == 403
    v = decide(who, v["run_id"], "haram", "reserve")
    assert v["status"] == "reserved" and [s["step"] for s in v["deal"]["steps"]] == ["hold_vehicle", "charge_deposit", "issue_contract"]
    assert v["deal"]["amount"] == 100000


def test_saga_compensates_on_contract_failure(who):
    v = start(who, "C103", "TP-1011", [])
    v = decide(who, v["run_id"], "hong.plan")
    servers.FAULTS["mode"] = "contract_fail"
    v = decide(who, v["run_id"], "eungyeol", "reserve")
    assert v["status"] == "reserve_failed" and v["deal"]["compensated"]
    assert [s["step"] for s in v["deal"]["steps"]] == ["hold_vehicle", "charge_deposit", "issue_contract", "refund_deposit", "release_hold"]
    st = servers.commerce_state()
    pay = next(p for p in st["payments"] if p["run_id"] == v["run_id"])
    assert pay["refunded"] and all(h.get("released") for h in st["holds"] if h["run_id"] == v["run_id"])


def test_price_change_after_report_blocks_deal(who):
    v = start(who, "C102", "TP-1010", [])
    v = decide(who, v["run_id"], "hong.plan")
    servers.PRICE_OVERRIDE["TP-1010"] = 156
    v = decide(who, v["run_id"], "haram", "reserve")
    assert v["status"] == "reserve_failed" and "검증을 다시 받아야" in v["deal"]["error"] and not v["deal"]["compensated"]
    assert not any(p["run_id"] == v["run_id"] for p in servers.commerce_state()["payments"])   # 결제 전에 멈춘다


def test_edit_rechecks_and_verdict_cannot_change(who):
    v = start(who, "C102", "TP-1019", [])
    key = next(k for k, l in vf.iter_lines(v["draft"]) if l["kind"] == "price")
    v = decide(who, v["run_id"], "hong.plan", "edit", edits={"lines": {key: "가격이 오를 상품입니다. 지금 안 하면 손해입니다."}, "note": "현지 확인함"})
    codes = {i["code"] for i in v["issues"]}
    assert v["status"] == "pending_appraiser" and {"POLICY", "REF_MISSING"} <= codes and v["needs_audit"]
    assert "컨설턴트 의견: 현지 확인함" in vf.render_text(v["draft"])
    v = decide(who, v["run_id"], "hong.plan", "edit", edits={"headline": "파리 로맨스 6일 2027년 시즌 · 여행 추천 95점"})
    assert any(i["code"] == "VERDICT_MISMATCH" and not i["fixable"] for i in v["issues"])
    v = decide(who, v["run_id"], "hong.plan", "reject", comment="다시")
    assert v["status"] == "rejected"


def test_revise_request_reruns_writer(who):
    v = start(who, "C103", "TP-1017", [])
    v = decide(who, v["run_id"], "kim.plan", "revise", comment="산악열차 대체 동선 강조")
    assert v["status"] == "pending_appraiser" and any("컨설턴트 요청: 산악열차 대체 동선 강조" in h["text"] for h in v["history"] if h["stage"] == "writer")


def test_flood_total_loss_is_not_recommended(who):
    v = start(who, "C101", "TP-1016", [])
    assert v["verdict"]["score"] == 0 and v["verdict"]["label"] == "여행 비추천" and v["needs_audit"]
    assert "자연재해·입국제한" in vf.render_text(v["draft"])


def test_no_inspection_no_verdict(who):
    with pytest.raises(runner.RunError) as e:
        start(who, "C101", "TP-1006", [])
    assert e.value.status == 409


def test_durable_resume_after_restart(who):
    v = start(who, "C103", "TP-1011", [])
    old = runner.GRAPH
    try:
        runner.GRAPH = vf.build(runner._make_checkpointer())   # 서버 재시작을 흉내 — 현재 backend(SQLite/Postgres)를 그대로 다시 연다
        assert runner.pending(v["run_id"])["stage"] == "appraiser"
        v = decide(who, v["run_id"], "hong.plan")
        assert v["status"] == "published"
    finally:
        runner.GRAPH = old


def test_tokens_never_stored_in_checkpoint(who):
    v = start(who, "C101", "TP-1005", ["loan"])
    if type(runner.GRAPH.checkpointer).__name__ == "PostgresSaver":
        import psycopg
        from app.config import settings
        conn = psycopg.connect(settings.database_url, autocommit=True, connect_timeout=5)
        try:
            raw = conn.execute("select checkpoint from checkpoints").fetchall()
        finally:
            conn.close()
    else:
        raw = sqlite3.connect(runner.CHECKPOINT_DB).execute("select checkpoint from checkpoints").fetchall()
    parts = []
    for r in raw:
        x = r[0]
        if not x:
            continue
        parts.append(bytes(x) if isinstance(x, (bytes, memoryview)) else json.dumps(x, ensure_ascii=False, default=str).encode())
    blob = b"".join(parts)
    assert b"eyJ" not in blob and v["run_id"] not in vf.AGENT_TOKENS

def test_archive_all_refunds_releases_and_blocks_resume(who):
    """시연 초기화(보관 방식): 실행은 지우지 않고 보관, 열린 예약금 환불·잡아 둔 좌석 해제·jobs 비움 — 원장에는 기록이 남는다."""
    v = start(who, "C102", "TP-1010", ["loan"])          # TP-1013 은 앞 시험의 예약이 남아 있다(commerce 는 시험 간 유지)
    v = decide(who, v["run_id"], "hong.plan")
    v = decide(who, v["run_id"], "haram", "reserve")
    assert v["status"] == "reserved"
    job_key = f"{settings.today}:C102:TP-1010"
    runner.STORE.mark_job(job_key, v["run_id"])
    servers.PRICE_OVERRIDE["TP-1010"] = 156
    out = runner.archive_all("choi.ops")
    assert out["archived"] >= 1 and out["refunded"] >= 1 and out["holds_released"] >= 1 and out["jobs_cleared"] >= 1
    st = servers.commerce_state()
    pay = next(p for p in st["payments"] if p["run_id"] == v["run_id"])
    assert pay["refunded"]
    assert all(h.get("released") for h in st["holds"] if h["run_id"] == v["run_id"])
    row = runner.STORE.get(v["run_id"])
    assert row["status"] == "archived" and row["status_label"].startswith("보관")
    assert runner.open_customer_run("C102", "TP-1010") is None                     # 보관된 검증은 다시 받을 수 있다(막지 않는다)
    assert runner.any_customer_run("C102", "TP-1010") is None                      # 밤사이 배치도 막지 않는다
    assert not runner.STORE.job_done(job_key)                                      # 밤사이 요청을 다시 처리할 수 있다
    assert not servers.PRICE_OVERRIDE                                              # 가격 장애도 해제
    with pytest.raises(runner.RunError) as e:
        decide(who, v["run_id"], "haram", "reserve")
    assert e.value.status == 409 and "보관" in e.value.desc                        # 보관된 실행은 재개할 수 없다
