"""Knowledge Lake·관계 그래프·데이터 생성기. (Day024~038, Day095~098)"""
import importlib.util
import json
import re
import tempfile
from pathlib import Path

from app.config import PINNED, ROOT
from app.lake.runtime import lake
from app.mcp import servers


def test_six_formats_and_layers():
    s = lake().report.summary()
    assert s["raw_files"] == 25 and s["clean_docs"] == 25 and not s["failed"]
    assert set(s["by_format"]) == {"xlsx", "scan", "html", "md", "pptx", "hwpx"}
    assert s["by_class"] == {"public": 18, "internal": 4, "restricted": 3}


def test_committed_raw_matches_generator():
    """커밋된 data/raw 는 생성기(기준일 고정)가 만든 것과 바이트까지 같다 — 데이터가 코드로 재현된다."""
    spec = importlib.util.spec_from_file_location("make_data", ROOT / "data" / "make_data.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    out = Path(tempfile.mkdtemp())
    mod.generate(PINNED, out)
    for f in (ROOT / "data" / "raw").rglob("*"):
        if f.is_file():
            assert f.read_bytes() == (out / "raw" / f.relative_to(ROOT / "data" / "raw")).read_bytes(), f.name
    assert (ROOT / "data" / "manifest.json").read_bytes() == (out / "manifest.json").read_bytes()


def test_ocr_fallback_and_review_page():
    scans = lake().scans
    assert any(p["method"] == "ocr_accurate" for s in scans.values() for p in s["pages"])        # 1차 미달 → 2차 OCR 로 복원
    assert lake().report.review == [{"doc_id": "INS-TP1012", "page": 3, "title": "안전·특기사항", "confidence": 0.75}]
    assert not any("□" in c.text for c in lake().chunks)                                        # 훼손 글자는 색인에 없다
    ins = servers.get_inspection("TP-1012")
    assert ins["review_pages"] == [3] and not ins["pages"][2]["readable"] and ins["pages"][2]["text"] == ""


def test_inspection_expiry_is_relative_to_today():
    assert servers.get_inspection("TP-1020")["expired"] and servers.get_inspection("TP-1020")["age_days"] == 131
    assert not servers.get_inspection("TP-1013")["expired"]


def test_masking_before_index():
    text = " ".join(c.text for c in lake().chunks)
    for raw in ("010-4821-7730", "gaon.moon@example.com", "110-23-456789", "830212-2345678", "M123A4567"):
        assert raw not in text
    assert lake().report.masked == {"계좌번호": 1, "휴대전화": 2, "이메일": 1, "여권번호": 1, "주민등록번호": 1}


def test_class_filter_hides_restricted_before_search():
    for q in ("TP-1012 공급원가 상품화비용 마진", "문가온 고객 상담", "미스터리 쇼퍼 점검"):
        for h in lake().search(q, "internal", k=8):
            assert h["class"] != "restricted"
    assert any(h["doc_id"] == "CST-PURCHASE" for h in lake().search("TP-1012 공급원가 예정마진", "restricted", k=6))


def test_graph_pending_recalls_and_rejected_items():
    from app.graph.cypher import TEMPLATES, run
    r = run(lake().graph, TEMPLATES["pending_recalls"], {}, "public")
    assert [(x["v.id"], x["r.id"]) for x in r.rows] == [("TP-1002", "TA-2025-014"), ("TP-1007", "TA-2024-031"),
                                                       ("TP-1010", "TA-2026-021"), ("TP-1012", "TA-2026-032"),
                                                       ("TP-1015", "TA-2026-007"), ("TP-1016", "TA-2026-007"),
                                                       ("TP-1017", "TA-2026-011"), ("TP-1018", "TA-2026-011")]
    rejected = {x["item"].get("type") or x["item"].get("label") for x in lake().graph.rejected}
    assert rejected == {"INTERESTED_IN", "Branch"}           # 스키마 밖 관계(고객→패키지)·라벨(지점)은 검증 층이 버린다


def test_verdict_rule_document_matches_code():
    """고객 공개 검증 기준표의 숫자 = 코드의 숫자. 문서만 바꾸고 코드를 안 바꾸면 이 테스트가 깨진다."""
    doc = (ROOT / "data" / "raw" / "rules" / "verdict_rule.md").read_text(encoding="utf-8")
    for phrase in ("80점 이상은 '여행 추천'", "60점 미만은 '여행 비추천'", "경미한 운영 차질이면 8점", "중대 안전사고이면 30점", "1건당 2점(최대 6점)",
                   "여행 경보 미조치 1건마다 10점", "300km 마다 2점(최대 10점)", "공급 계약 변경 3회 이상은 3점", "재판매·위탁 판매 이력은 5점",
                   "5% 넘게 낮으면 5점을 더한다", "10% 넘게 높으면 10점", "120일을 넘었으면 5점", "판독할 수 없는 감사 문서 페이지가 있으면 5점",
                   "점수를 0점으로 하고"):
        assert phrase in doc, phrase
    base = {"accident": "정상", "repaired": 0, "pending_recalls": [], "km_steps": 0, "owners": 1, "price_gap_pct": 0.0}
    assert servers.score(base)["score"] == 100
    assert servers.score(base | {"accident": "중대 안전사고", "repaired": 3})["score"] == 64
    assert servers.score(base | {"pending_recalls": ["TA-X"]})["verdict"] == "조건부"               # 조건이 남으면 '추천' 불가
    assert servers.score(base | {"flood": True})["score"] == 0 and servers.score(base | {"flood": True})["verdict"] == "비추천"
    assert servers.score(base | {"inspection_exists": False})["verdict"] == "검증 불가"


def test_fair_price_excludes_direct_trade_comps():
    f = servers.fair_price("TP-1012")
    assert f["fair"] == 100 and f["band"] == "저렴"
    excluded = [c for c in servers.get_comps("타이베이 미식 3일", 2027) if c["id"] in f["comps_excluded"]]
    assert excluded and all(c["reliability"] == "낮음" for c in excluded)


def test_manifest_dates_are_anchor_relative():
    m = json.loads((ROOT / "data" / "manifest.json").read_text(encoding="utf-8"))
    assert m["anchor"] == PINNED.isoformat()
    ins = next(d for d in m["documents"] if d["doc_id"] == "INS-TP1013")
    assert ins["date"] == "2027-06-13"
    assert re.match(r"\d{4}-\d{2}-\d{2}", json.loads((ROOT / "data" / "raw" / "customers" / "requests.json").read_text(encoding="utf-8"))[0]["requested_at"])
