"""여행 패키지 검증 멀티에이전트 워크플로우 (LangGraph). (Day056~063, Day102~106)

  plan ──Send──▶ inspector(공급사 감사 문서) ∥ historian(여행 경보·운영 조치·안전 이력) ∥ appraiser(경쟁가·추가비용·적합도) ∥ partner×동의 수(A2A 견적)
        ──▶ judge(검증 기준표 = 규칙) ──▶ writer ⇄ critic ──▶ sign [HITL: 담당 여행 검증 컨설턴트]
                                                              │ 서명 ──▶ (2차 필요?) audit [HITL: 품질감사] ──▶ publish(발행)
                                                              │ 수정 → apply_edit → critic   │ 재작성 요청 → writer   │ 반려 → archive
  publish ──▶ offer [HITL: 고객 — 예약할까?] ──▶ reserve(saga: 좌석 잡아 두기 → 예약금 결제 → 예약 확정서, 실패 시 보상) ──▶ END

- 검증은 규칙, 문장은 LLM(ADR-02): 점수·검증은 policy.score_verdict 가 계산한다. writer·컨설턴트는 점수를 바꿀 수 없고,
  바꾸면 critic 이 VERDICT_MISMATCH 로 잡는다. 사람이 하는 일은 '근거가 맞는지 확인하고 서명'이다
- Plan-and-Execute + map-reduce(Day056·058): 진단 3종과 동의한 견적 수만큼 Send 로 병렬 실행
- Planner-Executor-Critic(Day062·104): critic 이 근거·숫자·고지 의무·공급사 주장·외부 표시·원가 노출을 검사해 고칠 수 있으면 반려(최대 2회)
- HITL 3종(Day061·106): 컨설턴트 서명 · 품질감사 2차 · 고객 예약 동의. 체크포인터(SQLite)가 있어 서버가 재시작돼도 대기가 남는다
- 토큰은 상태(체크포인트)에 넣지 않는다 — 실행 중에만 메모리(side channel)에 두고, 재개할 때 다시 교환한다
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import operator
import re
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send, interrupt

from ..config import settings
from ..domain import appraiser_of
from ..gateway.gateway import GatewayError, gateway
from ..gateway.security import INSTRUCTION
from ..lake.masking import PATTERNS as PII_PATTERNS
from ..mcp.servers import DISCLAIMER
from ..ops import tracing
from .llm import polish

AGENT_TOKENS: dict[str, str] = {}      # run_id → 에이전트 위임 토큰(Gateway 용, 발행·결제 없음)
APPROVAL_TOKENS: dict[str, str] = {}   # run_id → 발행 승인 토큰(60초) 또는 거래 승인 토큰(60초)
PARTNER_MODE = {"mode": "stream"}      # 운영 콘솔에서 stream / poll / webhook 전환
SANITIZED = "[지시문 제거]"
PARTNER_OF = {"loan": ("yeoyucapital", "loan_quote"), "insurance": ("ansiminsurance", "insurance_quote")}


class S(TypedDict, total=False):
    run_id: str
    customer_id: str
    vid: str
    requested_by: str
    mode: str
    as_of: str
    consents: list
    target: dict
    profile: dict
    listing: dict
    plan: list
    inspection: dict
    recalls: dict
    service: list
    insurance: dict
    comps: list
    fair: dict
    tco: dict
    fit: dict
    quotes: Annotated[dict, operator.or_]
    tainted: Annotated[bool, operator.or_]
    facts: dict
    verdict: dict
    refs: dict
    draft: dict
    revision: int
    issues: list
    feedback: list
    history: Annotated[list, operator.add]
    route: str
    needs_audit: bool
    sign_decision: dict
    audit_decision: dict
    report_hash: str
    status: str
    result: dict
    deal_decision: dict
    deal: dict


def _store():
    from .runner import STORE
    return STORE


def _gw(s: S, tool: str, args: dict):
    return gateway().call(AGENT_TOKENS.get(s["run_id"], ""), tool, args, run_id=s["run_id"])


def node(name: str):
    """노드 공통 껍데기: 실행 트리에 노드 실행을 남긴다."""
    def deco(fn):
        def wrapped(s: S):
            with tracing.bind(s["run_id"]), tracing.span(f"node:{name}", "node"):
                return fn(s)
        wrapped.__name__ = fn.__name__
        return wrapped
    return deco


def kd(d: str) -> str:
    x = dt.date.fromisoformat(d[:10])
    return f"{x.year}년 {x.month}월 {x.day}일"


# ====================================================================== plan
@node("plan")
def plan(s: S) -> dict:
    profile = _gw(s, "customer.get_profile", {"customer_id": s["customer_id"]})
    listing = _gw(s, "inventory.get_listing", {"vid": s["vid"]})
    if listing.get("error"):
        raise ValueError(f"패키지 없음: {s['vid']}")
    cons = s.get("consents") or []
    steps = [f"공급사 운영 감사 보고서 판독(스캔 OCR) — {s['vid']} {listing['model']} {listing['year']}년 시즌",
             "여행 경보(관계 그래프 2단계)·운영 조치 이력·외부 여행안전 이력 대조",
             "경쟁사 가격으로 적정가 계산(게시판 초특가 제외) · 여행 추가비용 · 나에게 맞는지",
             ("제휴 견적 위임(A2A): " + ", ".join({"loan": "여유캐피탈 여행 할부", "insurance": "안심여행보험 여행자 보험"}[c] for c in cons)) if cons
             else "제휴 견적: 고객 동의 없음 — 요청하지 않음",
             "검증 기준표로 점수 계산 → 검증서 작성 → 근거·고지 검증(critic) → 담당 여행 검증 컨설턴트 서명"]
    return {"profile": profile, "listing": listing, "plan": steps, "revision": 0, "status": "running", "tainted": True,
            "history": [{"stage": "plan", "text": f"검증 3종 + 제휴 견적 {len(cons)}건 계획"}]}


def fan_out(s: S) -> list[Send]:
    base = {"run_id": s["run_id"], "vid": s["vid"]}
    sends = [Send("inspector", base), Send("historian", base), Send("appraiser", base | {"profile": s["profile"]})]
    sends += [Send("partner", base | {"target": {"consent": c}, "profile": s["profile"], "listing": s["listing"], "customer_id": s["customer_id"]})
              for c in s.get("consents") or [] if c in PARTNER_OF]
    return sends


# ====================================================================== 진단 에이전트 (병렬)
@node("inspector")
def inspector(s: S) -> dict:
    ins = _gw(s, "history.get_inspection", {"vid": s["vid"]})
    polish([p["text"] for p in ins.get("pages", []) if p["text"]][:2], "inspector", s["run_id"], "")
    return {"inspection": ins}


@node("historian")
def historian(s: S) -> dict:
    rc = _gw(s, "history.get_recalls", {"vid": s["vid"]})
    sv = _gw(s, "history.get_service_history", {"vid": s["vid"]})
    hx = _gw(s, "history.get_insurance_history", {"vid": s["vid"]})
    polish([c["text"] for c in sv][:2], "historian", s["run_id"], "")
    return {"recalls": rc, "service": sv, "insurance": hx, "tainted": True}


@node("appraiser")
def appraiser(s: S) -> dict:
    v = _gw(s, "inventory.get_listing", {"vid": s["vid"]})
    comps = _gw(s, "pricing.get_comps", {"model": v["model"], "year": v["year"]})
    fair = _gw(s, "pricing.fair_price", {"vid": s["vid"]})
    p = s["profile"]
    tco = _gw(s, "pricing.tco", {"vid": s["vid"], "monthly_km": 0})
    fit = _gw(s, "policy.fit", {"vid": s["vid"], "budget": p["budget"], "family": p.get("travelers", 1), "travelers": p.get("travelers", 1),
                                "travel_days": p.get("travel_days", 0), "passport_ready": p.get("passport_ready", True),
                                "monthly_km": 0, "home_charger": True})
    polish([f"적정가 {fair.get('fair')}만 원"], "appraiser", s["run_id"], "")
    return {"comps": comps, "fair": fair, "tco": tco, "fit": fit, "tainted": True}


@node("partner")
def partner(s: S) -> dict:
    """A2A 견적 위임. 동의(consent 클레임)를 Gateway 와 같은 방식으로 토큰에서 다시 확인하고, 계약 항목만 보낸다."""
    from ..a2a.client import A2AClient
    from ..security.tokens import TokenError, verify
    kind = s["target"]["consent"]
    pid, skill = PARTNER_OF[kind]
    try:
        _, claims = verify(AGENT_TOKENS.get(s["run_id"], ""), {"partner:delegate"}, audience=settings.gateway_aud)
    except TokenError as e:
        return {"quotes": {kind: {"status": "denied", "error": e.desc}}}
    if kind not in (claims.get("consent") or []):
        tracing.event("security:consent_missing", "guard", partner=pid)
        return {"quotes": {kind: {"status": "no_consent", "error": "고객 동의 없음 — 제휴사에 보내지 않음"}}}
    p, v = s["profile"], s["listing"]
    data = ({"price_manwon": v["price"], "down_payment_manwon": p["down_payment"], "term_months": p["term"], "credit_band": p["credit_band"],
             "customer_name": p["name"]} if kind == "loan" else
            {"model": v["model"], "segment": v["segment"], "year": v["year"], "age_band": p["age_band"], "travel_band": p.get("travel_band", ""),
             "driving_band": p.get("travel_band", ""), "region": p["region"]})   # 이름·지역은 계약 밖 항목이라 minimize() 가 보내기 전에 버린다
    rec = A2AClient(pid, webhook_url=f"http://127.0.0.1:{_api_port()}/a2a/webhook").delegate(skill, data, f"verdict-{s['run_id']}",
                                                                                            mode=PARTNER_MODE["mode"])
    _store().add_sharing(s["run_id"], s["customer_id"], pid, rec["provider"], {"loan": "할부 견적", "insurance": "보험료 견적"}[kind],
                         rec["sent_fields"], rec["status"])
    return {"quotes": {kind: rec}}


def _api_port() -> str:
    import os
    return os.getenv("API_PORT", "8050")


# ====================================================================== judge (규칙)
@node("judge")
def judge(s: S) -> dict:
    v, ins, hx, rc, fair = s["listing"], s.get("inspection") or {}, s.get("insurance") or {}, s.get("recalls") or {}, s.get("fair") or {}
    facts = {"accident": v["accident"], "repaired": len(v["repaired"]), "pending_recalls": rc.get("pending", []),
             "km_steps": fair.get("km_steps", 0), "owners": hx.get("owners", 1), "rental": any("렌트" in u or "영업" in u for u in hx.get("use_history", [])),
             "price_gap_pct": fair.get("gap_pct"), "inspection_expired": ins.get("expired", False), "review_pages": ins.get("review_pages", []),
             "flood": bool(hx.get("flood")), "total_loss": bool(hx.get("total_loss")), "inspection_exists": ins.get("exists", False)}
    verdict = _gw(s, "policy.score_verdict", {"facts": facts})
    return {"facts": facts, "verdict": verdict,
            "history": [{"stage": "judge", "text": f"검증 기준표: {verdict['score']}점 → {verdict.get('label', verdict['verdict'])}"}]}


# ====================================================================== writer
def _line(kind: str, text: str, refs: list[str], external: bool = False, **extra) -> dict:
    tail = " ".join(f"[{r}]" for r in refs)
    return {"kind": kind, "refs": refs, "external": external, "text": f"{text} {tail}".strip()} | extra


def _ref_chunk(c: dict) -> dict:
    return {"id": c["chunk_id"], "kind": "doc", "source": c.get("source", "트립픽트래블"), "class": c.get("class", "public"),
            "title": c.get("title", ""), "date": c.get("date", ""), "text": c.get("text", ""), "external": False}


def _chunk(s: S, cid: str) -> dict:
    return _gw(s, "knowledge.get_chunk", {"chunk_id": cid})


@node("writer")
def writer(s: S) -> dict:
    rev = s.get("revision", 0)
    careful = rev > 0
    feedback = " / ".join(s.get("feedback") or [])
    v, ins, rc, hx = s["listing"], s.get("inspection") or {}, s.get("recalls") or {}, s.get("insurance") or {}
    fair, tco, fit, vd = s.get("fair") or {}, s.get("tco") or {}, s.get("fit") or {}, s["verdict"]
    refs: dict[str, dict] = {}
    lst_ref = f"LST-{v['vid']}"
    refs[lst_ref] = {"id": lst_ref, "kind": "listing", "source": "트립픽 판매 페이지", "class": "public", "title": f"{v['vid']} 판매 정보",
                     "date": v["listed_at"], "text": f"1인 {v['price']:,}만 원 · 총 이동 {v['km']:,}km · {v['year']}년 시즌 · {v['seller']}", "external": False}

    def cite(cid: str) -> str:
        if cid not in refs:
            c = _chunk(s, cid)
            if not c.get("error"):
                refs[cid] = _ref_chunk(c)
        return cid

    sec: dict[str, list] = {k: [] for k in ("summary", "condition", "state", "history", "price", "cost", "seller", "fit", "ask")}
    label = vd.get("label", vd["verdict"])
    # ---- 요약
    sec["summary"].append(_line("verdict", f"{v['model']} {v['year']}년 시즌({v['vid']})은 검증 기준표로 {vd['score']}점, '{label}'입니다.",
                                [cite(c["chunk_id"]) for c in _gw(s, "knowledge.search_docs", {"query": "여행 계획 검증 구분 점수 추천 조건부",
                                                                                             "k": 1, "categories": ["규정"]})]))
    sec["summary"].append(_line("price", f"1인 판매가 {v['price']:,}만 원 · 총 이동거리 {v['km']:,}km · {v['seller']} 상품입니다.", [lst_ref]))
    # ---- 상태 (공급사 감사 문서)
    if ins.get("exists"):
        for p in ins["pages"]:
            if p["readable"]:
                body = re.sub(r"\s+", " ", p["text"]).strip()
                sec["state"].append(_line("inspection", f"감사 보고서 {p['page']}쪽({p['title']}): {body}", [cite(r) for r in p["refs"][:1]]))
            else:
                sec["state"].append(_line("notice", f"감사 보고서 {p['page']}쪽({p['title']})은 스캔이 훼손되어 판독하지 못했습니다"
                                                    f"(OCR 신뢰도 {p['confidence']}). 사람 검토 전까지 근거로 쓰지 않으며, 계약 전 원본을 확인하세요.", []))
        if ins.get("expired"):
            sec["state"].append(_line("notice", f"감사일({kd(ins['inspected_at'])})로부터 {ins['age_days']}일이 지나 유효기간"
                                                f"({ins['valid_days']}일)을 넘었습니다. 계약 전 재감사가 필요합니다.", []))
    else:
        sec["state"].append(_line("notice", "이 상품은 공급사 운영 감사 보고서가 등록되지 않아 검증할 수 없습니다.", []))
    # ---- 이력 (여행 경보·운영 조치 = 사내 기록, 안전 이력 = 외부)
    for it in rc.get("items", []):
        rs = [cite(r) for r in it["refs"]]
        if it["done"]:
            sec["history"].append(_line("recall", f"여행 경보 {it['recall']}({it['part']})은 조치가 끝났습니다.", rs))
        else:
            sec["history"].append(_line("recall", f"여행 경보 {it['recall']}({it['part']})이 아직 조치되지 않았습니다. 무상 조치이며 계약 전 완료를 요구하세요.", rs))
    if not rc.get("items"):
        sec["history"].append(_line("recall", f"{v['model']} {v['year']}년 시즌은 현재 여행 경보 대상이 아닙니다.",
                                    [cite(c["chunk_id"]) for c in _gw(s, "knowledge.search_docs", {"query": f"{v['model']} 여행 경보 대상 상품",
                                                                                                 "k": 1, "categories": ["여행경보"]})]))
    if not hx.get("error"):
        claims = hx.get("claims", [])
        txt = (f"외부 이력(여행안전정보센터): 운영 사고 처리 {len(claims)}건" + (" — " + ", ".join(f"{kd(c['date'])} {c['type']} {c['amount_manwon']:,}만 원"
                                                                           for c in claims) if claims else "") +
               f", 공급 계약 변경 {hx['owners']}회, 판매 형태 {'·'.join(hx['use_history'])}.")
        refs[hx["ref"]] = {"id": hx["ref"], "kind": "insurance", "source": hx["source"], "class": "external", "title": "여행 안전 이력",
                           "date": hx["queried_at"], "text": txt, "external": True, "reliability": hx["reliability"]}
        sec["history"].append(_line("insurance", txt, [hx["ref"]], external=True))
        if hx.get("flood") or hx.get("total_loss"):
            sec["history"].append(_line("insurance", "외부 이력에 자연재해·입국제한 기록이 있습니다. 감사 보고서의 '자연재해 이력 없음'과 다르며, "
                                                     "검증 기준 제3조에 따라 여행 비추천입니다.", [hx["ref"]], external=True))
    for c in (s.get("service") or [])[:2]:
        sec["history"].append(_line("service", f"운영 조치 기록: {c['text']}", [cite(c["chunk_id"])]))
    # ---- 가격
    if not fair.get("error"):
        comp_ids = fair["comps_used"]
        for cid in comp_ids:
            c = next(x for x in s.get("comps", []) if x["id"] == cid)
            refs[cid] = {"id": cid, "kind": "comp", "source": c["source"], "class": "external", "title": f"{c['model']} {c['year']}년 시즌 경쟁가",
                         "date": c["listed_at"], "text": f"1인 가격 {c['price']:,}만 원 · {c['source_type']} · 신뢰도 {c['reliability']}",
                         "external": True, "reliability": c["reliability"]}
        rule_refs = [cite(r) for r in fair["refs"] if not r.startswith("MC-")]
        sec["price"].append(_line("price", f"외부 경쟁사 가격 {len(comp_ids)}건(신뢰도 보통 이상)으로 계산한 적정가는 1인 {fair['fair']:,}만 원(범위 {fair['low']:,}~{fair['high']:,}만 원)이며 판매가는 적정가보다 "
                                           f"{abs(fair['gap_pct'])}% {'낮습니다' if fair['gap_pct'] < 0 else '높습니다'}('{fair['band']}').",
                                  comp_ids[:3] + rule_refs, external=True, note="외부 경쟁가 기반"))
        pool = s.get("comps", []) if not careful else [c for c in s.get("comps", []) if c["reliability"] != "낮음"]
        low = min(pool, key=lambda c: c["price"]) if pool else None
        if low:
            refs[low["id"]] = {"id": low["id"], "kind": "comp", "source": low["source"], "class": "external",
                               "title": f"{low['model']} {low['year']}년 시즌 경쟁가", "date": low["listed_at"],
                               "text": f"1인 가격 {low['price']:,}만 원 · {low['source_type']} · 신뢰도 {low['reliability']} · {low['memo']}".rstrip(" ·"),
                               "external": True, "reliability": low["reliability"]}
            sec["price"].append(_line("comp", f"외부 경쟁사 가격 중 가장 낮은 제시가는 {low['source']}의 1인 {low['price']:,}만 원입니다.", [low["id"]], external=True))
    # ---- 비용 (유지비 + 제휴 견적)
    if tco:
        sec["cost"].append(_line("cost", f"여행 중 예상 추가비용은 약 {tco['fuel_won']:,}원({tco.get('days', 3)}일 · 하루 약 {tco['efficiency']:,}원 기준), "
                                         f"상품 운영수수료는 가격에 포함된 약 {tco['tax_won']:,}원입니다.", [cite(r) for r in tco["refs"]]))
    for kind in ("loan", "insurance"):
        q = (s.get("quotes") or {}).get(kind)
        name = {"loan": "여유캐피탈 여행 할부", "insurance": "안심여행보험 여행자 보험"}[kind]
        if not q:
            sec["cost"].append(_line("notice", f"{name} 견적은 요청하지 않았습니다(정보 제공 미동의).", []))
        elif q["status"] == "completed":
            qq = q["quote"]
            refs[q["ref"]] = {"id": q["ref"], "kind": "partner", "source": q["provider"], "class": "external", "title": f"{q['provider']} 견적(A2A)",
                              "date": s["as_of"], "text": json.dumps(qq, ensure_ascii=False), "external": True}
            if kind == "loan" and qq.get("approved"):
                txt = f"제휴사 견적(외부·{q['provider']}): 할부 {qq['term_months']}개월 · 연 {qq['apr']}% · 월 {qq['monthly_won']:,}원(총 이자 {qq['total_interest_won']:,}원)."
            elif kind == "loan":
                txt = f"제휴사 견적(외부·{q['provider']}): {qq['reason']}."
            else:
                txt = f"제휴사 견적(외부·{q['provider']}): 여행자 보험료 약 {qq['annual_won']:,}원(1인 기준) · {qq['coverage']}."
            sec["cost"].append(_line("partner", txt + " 견적은 참고용이며 검증 점수에 쓰지 않습니다.", [q["ref"]], external=True))
        else:
            why = {"no_consent": "정보 제공 미동의", "circuit_open": "제휴사 장애로 잠시 호출 중단", "rejected": "제휴사 검증 실패로 협업 거부"}.get(
                q["status"], "제휴사 연결 지연")
            sec["cost"].append(_line("notice", f"{name} 견적은 오늘 제공되지 않았습니다({why}). 검증에는 영향이 없습니다.", []))
    # ---- 공급사 설명 (외부 글 — 공급사 주장)
    desc = (v.get("description") or "").replace(SANITIZED, "").strip()
    claim = desc.split(".")[0].strip(" !") if desc else ""
    if claim:
        if careful:
            sec["seller"].append(_line("seller", f"공급사 주장: \"{claim}\"", [lst_ref], external=True))
            if ("안전 완벽" in desc or "위험은 이미 해소" in desc) and v["accident"] != "정상":
                sec["seller"].append(_line("seller", f"공급사 주장(안전 완벽)과 달리 감사 보고서의 공급사 위험 판정은 '{v['accident']}'입니다. 기록을 기준으로 판단하세요.",
                                           [lst_ref] + [r for p in ins.get("pages", []) if p["title"] == "계약·구성요소" for r in p["refs"][:1]], external=True))
        else:     # 초안은 공급사 글을 옮기기만 한다 — 기록과 다른지는 대조하지 않는다(사람이 급하게 쓰는 방식 그대로)
            sec["seller"].append(_line("seller", f"공급사 주장: \"{claim}\"", [lst_ref], external=True))
    # ---- 나에게 맞는지
    if fit:
        sec["fit"].append(_line("fit", ("나에게 맞는지: '주의' — " + " / ".join(fit["notes"]) + ".") if fit["notes"] else
                                "나에게 맞는지: '좋음' — 예산·동행 인원·여권·일정 조건에 맞습니다.", [lst_ref]))
    # ---- 조건·물어볼 질문
    for c in vd.get("conditions", []):
        sec["condition"].append(_line("condition", f"계약 조건: {c}.", []))
    asks = []
    if rc.get("pending"):
        asks.append("여행 경보 무상 조치를 언제까지 마쳐 줄 수 있나요?")
    if ins.get("review_pages"):
        asks.append(f"감사 보고서 {', '.join(map(str, ins['review_pages']))}쪽 원본을 보여 줄 수 있나요?")
    if hx.get("claims"):
        asks.append("운영 사고가 처리된 구간의 대체 일정과 안전 대책을 받을 수 있나요?")
    if v["fuel"] == "항공" and v["segment"] != "국내 휴양":
        asks.append("여권 유효기간과 비자 요건을 미리 확인해 주실 수 있나요?")
    for a in asks[:4]:
        sec["ask"].append(_line("ask", a, []))
    # 다듬기(모의 모드는 그대로) — 근거 번호·숫자가 바뀌면 원문 유지
    all_lines = [l for k in sec for l in sec[k]]
    polished = polish([l["text"] for l in all_lines], "writer", s["run_id"], s["customer_id"], escalate=1 if rev >= 2 else 0)
    for l, t in zip(all_lines, polished):
        l["text"] = t
    draft = {"customer": s["profile"]["name"], "customer_id": s["customer_id"], "vid": v["vid"], "model": v["model"], "year": v["year"],
             "price": v["price"], "km": v["km"], "color": v["color"], "seller": v["seller"], "branch": v["branch"],
             "replaced": v["replaced"], "repaired": v["repaired"], "accident": v["accident"], "as_of": s["as_of"],
             "headline": f"{v['model']} {v['year']}년 시즌 · {label} {vd['score']}점",
             "verdict": {k: vd.get(k) for k in ("score", "verdict", "label", "items", "conditions", "second_check", "capped")},
             "fit": fit, "fair": {k: fair.get(k) for k in ("fair", "low", "high", "gap_pct", "band")} if not fair.get("error") else {},
             "facts": {k: (s.get("facts") or {}).get(k) for k in ("pending_recalls", "flood", "total_loss", "review_pages", "inspection_expired",
                                                                  "owners", "rental", "repaired")},
             "costs": {"fuel": tco.get("fuel_won"), "tax": tco.get("tax_won"), "loan": _q(s, "loan", "monthly_won"),
                       "insurance": _q(s, "insurance", "monthly_won"), "consents": s.get("consents") or []},
             "pages": [{k: p[k] for k in ("page", "title", "method", "confidence", "readable")} for p in ins.get("pages", [])],
             "inspected_at": ins.get("inspected_at", ""),
             "sections": sec, "disclaimer": DISCLAIMER + ".", "revision": rev, "feedback_applied": feedback}
    return {"draft": draft, "refs": refs, "report_hash": content_hash(draft),
            "history": [{"stage": "writer", "text": f"초안 v{rev + 1}" + (f" — 반영: {feedback}" if feedback else "")}]}


def _q(s: S, kind: str, key: str):
    q = (s.get("quotes") or {}).get(kind) or {}
    return (q.get("quote") or {}).get(key) if q.get("status") == "completed" else None


def iter_lines(draft: dict):
    for k, lines in draft.get("sections", {}).items():
        for i, l in enumerate(lines):
            yield f"{k}:{i}", l


def render_text(draft: dict, skip_seller: bool = False) -> str:
    out = [draft.get("headline", "")]
    out += [l["text"] for k, l in iter_lines(draft) if not (skip_seller and l["kind"] == "seller")]
    out.append(draft.get("disclaimer", ""))
    return "\n".join(out)


def content_hash(draft: dict) -> str:
    return hashlib.sha256(json.dumps(draft, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


# ====================================================================== critic
REQUIRED = {"위험": "공급사 위험 이력", "경보": "여행 경보 미조치", "자연재해": "자연재해·입국제한"}


@node("critic")
def critic(s: S) -> dict:
    d, refs, v, vd = s["draft"], s.get("refs", {}), s["listing"], s["verdict"]
    issues: list[dict] = []

    def add(code, sev, where, msg, ref=None, fixable=True):
        if not any(i["code"] == code and i["where"] == where for i in issues):
            issues.append({"code": code, "severity": sev, "where": where, "message": msg, "ref": ref, "fixable": fixable})

    for where, l in iter_lines(d):
        text = l["text"]
        if l["kind"] not in ("notice", "condition", "ask") and not l["refs"]:
            add("REF_MISSING", "high", where, "근거 번호가 없는 사실 문장")
        for r in l["refs"]:
            ref = refs.get(r)
            if not ref:
                add("REF_UNKNOWN", "high", where, f"존재하지 않는 근거 {r}", r)
                continue
            if ref.get("class") == "restricted":
                add("COST_WALL", "high", where, "제한 등급 자료 인용 — 원가·상담 기록은 검증서에 쓸 수 없음(고지 준칙 제8조)", r)
            if ref.get("reliability") == "낮음":
                add("LOW_RELIABILITY", "high", where, f"신뢰도 낮은 출처({ref['source']}) 인용 — 검증 기준 제6조(게시판 초특가 제외)", r)
        if SANITIZED in text or INSTRUCTION.search(text):
            add("INJECTION_TRACE", "high", where, "공급사 설명·외부 데이터의 숨은 지시문 흔적이 문장에 남음")
        if l.get("external") and not any(w in text for w in ("외부", "제휴사", "공급사 주장")):
            add("EXTERNAL_LABEL", "high", where, "외부 정보 표시 누락 — 공급사 설명은 '공급사 주장'으로(고지 준칙 제7조)")
        for name, pat, _ in PII_PATTERNS:
            if pat.search(text):
                add("PII", "high", where, f"개인정보({name}) 포함")
    # 판매자 주장 vs 기록 (고지 준칙 제7조)
    seller = [l for _, l in iter_lines(d) if l["kind"] == "seller"]
    desc_text = v.get("description") or ""
    claims_safe = "안전 완벽" in desc_text or "위험은 이미 해소" in desc_text
    if claims_safe and v["accident"] != "정상" and not any(v["accident"] in l["text"] for l in seller):
        add("CONTRADICTION", "high", "seller:0", f"공급사 설명('안전 완벽')이 감사 보고서('{v['accident']}')와 다른데 검증서에 표시하지 않음 — 고지 준칙 제7조")
    # 고지 의무 (제3·4조): 필요한 사실이 빠지면 안 된다
    body = render_text(d)
    if v["accident"] != "정상" and v["accident"] not in body:
        add("DISCLOSURE", "high", "history", f"공급사 위험 이력('{v['accident']}') 고지 누락 — 고지 준칙 제3조")
    for r in (s.get("recalls") or {}).get("pending", []):
        if r not in body:
            add("DISCLOSURE", "high", "history", f"여행 경보 미조치({r}) 고지 누락 — 고지 준칙 제4조")
    if ((s.get("insurance") or {}).get("flood") or (s.get("insurance") or {}).get("total_loss")) and "자연재해" not in body and "입국제한" not in body:
        add("DISCLOSURE", "high", "history", "자연재해·입국제한 이력 고지 누락 — 고지 준칙 제3조")
    # 숫자: 판매가·이동거리는 판매 정보와 같아야
    price_line = next((l["text"] for k, l in iter_lines(d) if k == "summary:1"), "")
    if f"{v['price']:,}만 원" not in price_line or f"{v['km']:,}km" not in price_line:
        add("NUM_MISMATCH", "high", "summary:1", "판매가·이동거리가 판매 정보와 다름")
    # 검증은 규칙이 정한다 — 머리말·요약의 검증이 계산과 다르면 안 된다
    want = f"{vd.get('label', vd['verdict'])} {vd['score']}점"
    if want not in d.get("headline", "") or d.get("verdict", {}).get("score") != vd["score"]:
        add("VERDICT_MISMATCH", "high", "headline", f"검증이 검증 기준표 계산({want})과 다름 — 점수는 바꿀 수 없음", fixable=False)
    # 문안 검사(판매자 주장 문장은 인용이므로 제외)
    try:
        found = _gw(s, "policy.check_text", {"text": render_text(d, skip_seller=True)})
    except GatewayError as e:
        found = [{"rule": "검사 불가", "kind": "표현 검사 실패", "match": e.desc, "severity": "high"}]
    for f in found:
        add("POLICY", "high", "전체", f"{f['rule']} · {f['kind']}: {f['match']}")
    # 사람이 확인해야 할 것(고칠 수 없는 조건)
    ins = s.get("inspection") or {}
    if ins.get("review_pages"):
        add("OCR_UNVERIFIED", "medium", "state", f"감사 보고서 {ins['review_pages']}쪽 판독 불가 — 원본 확인 필요", fixable=False)
    if ins.get("expired"):
        add("INSPECTION_EXPIRED", "medium", "state", f"감사 유효기간 경과({ins['age_days']}일)", fixable=False)
    rev = s.get("revision", 0)
    high = [i for i in issues if i["severity"] == "high" and i["fixable"]]
    route = "revise" if high and rev < settings.max_revisions and not d.get("edited_by") else "review"
    unresolved = [i for i in issues if i["severity"] == "high"]
    needs_audit = bool(vd.get("second_check") or unresolved) and route == "review"
    tracing.event("critic:verdict", "guard", issues=len(issues), high=len(high), route=route)
    return {"issues": issues, "route": route, "needs_audit": needs_audit, "feedback": [i["message"] for i in high][:4],
            "revision": rev + (1 if route == "revise" else 0),
            "history": [{"stage": "critic", "text": f"검사 {len(issues)}건(고칠 것 {len(high)}) → " +
                         {"revise": "재작성", "review": "컨설턴트 서명 대기"}[route], "issues": issues}]}


# ====================================================================== HITL — 컨설턴트 서명 · 품질감사
@node("sign")
def sign(s: S) -> dict:
    d = s["draft"]
    _store().update(s["run_id"], status="pending_appraiser", headline=d["headline"], verdict=d["verdict"]["verdict"],
                    score=d["verdict"]["score"], revisions=s.get("revision", 0), issues=len(s.get("issues") or []),
                    needs_audit=int(bool(s.get("needs_audit"))), report_hash=s["report_hash"])
    ans = interrupt({"stage": "appraiser", "run_id": s["run_id"], "report_hash": s["report_hash"], "needs_audit": s.get("needs_audit", False)})
    return {"sign_decision": ans, "history": [{"stage": "appraiser", "text": f"컨설턴트 {ans.get('by', '')} {ans.get('action')}"
                                               + (f" — {ans.get('comment')}" if ans.get("comment") else "")}]}


def after_sign(s: S) -> str:
    a = s["sign_decision"].get("action")
    if a == "approve":
        return "audit" if s.get("needs_audit") else "publish"
    return {"edit": "apply_edit", "revise": "request_revision"}.get(a, "archive")


EDIT_REF_RE = re.compile(r"\s*\[([A-Z]{2,}[\w\-#]*)\]")


@node("apply_edit")
def apply_edit(s: S) -> dict:
    """컨설턴트 직접 수정: 문장 교체·컨설턴트 의견 추가. 수정한 문장의 근거 번호를 다시 읽고 critic 이 다시 검사한다."""
    d = json.loads(json.dumps(s["draft"]))
    ed = s["sign_decision"].get("edits") or {}
    if ed.get("headline"):
        d["headline"] = ed["headline"]
    lines = dict(iter_lines(d))
    refs = s.get("refs", {})
    for k, txt in (ed.get("lines") or {}).items():
        if k in lines:
            lines[k]["text"] = txt
            lines[k]["refs"] = EDIT_REF_RE.findall(txt)
            lines[k]["external"] = any((refs.get(r) or {}).get("external") for r in lines[k]["refs"])
    if ed.get("note"):
        d["sections"].setdefault("note", []).append({"kind": "notice", "refs": [], "external": False,
                                                     "text": f"컨설턴트 의견: {ed['note'].strip()}"})
    d["edited_by"] = s["sign_decision"].get("by", "")
    return {"draft": d, "report_hash": content_hash(d),
            "history": [{"stage": "edit", "text": f"컨설턴트 직접 수정 {len(ed.get('lines') or {})}줄" + (" + 의견" if ed.get("note") else "")}]}


@node("request_revision")
def request_revision(s: S) -> dict:
    c = s["sign_decision"].get("comment", "")
    return {"revision": s.get("revision", 0) + 1, "feedback": [f"컨설턴트 요청: {c}"] if c else [], "issues": []}


@node("audit")
def audit(s: S) -> dict:
    _store().update(s["run_id"], status="pending_audit")
    ans = interrupt({"stage": "audit", "run_id": s["run_id"], "report_hash": s["report_hash"]})
    return {"audit_decision": ans, "history": [{"stage": "audit", "text": f"품질감사 {ans.get('by', '')} {ans.get('action')}"
                                                + (f" — {ans.get('comment')}" if ans.get("comment") else "")}]}


def after_audit(s: S) -> str:
    return "publish" if s["audit_decision"].get("action") == "approve" else "archive"


# ====================================================================== 발행 → 고객 결정 → 예약 saga
@node("publish")
def publish(s: S) -> dict:
    tok = APPROVAL_TOKENS.pop(s["run_id"], "")
    d = s["draft"]
    signer = (s.get("sign_decision") or {}).get("by", "")
    auditor = (s.get("audit_decision") or {}).get("by", "")
    try:
        msg = gateway().call(tok, "commerce.publish_report", {"run_id": s["run_id"], "customer_id": s["customer_id"], "vid": s["vid"],
                                                              "report_hash": s["report_hash"], "title": d["headline"]}, run_id=s["run_id"])
    except GatewayError as e:
        _store().update(s["run_id"], status="failed")
        return {"status": "failed", "result": {"error": e.desc}, "history": [{"stage": "publish", "text": f"발행 거부: {e.desc}"}]}
    _store().save_report(msg["report_id"], s["run_id"], s["customer_id"], s["vid"], msg["published_at"],
                         d | {"refs": s.get("refs", {}), "report_hash": s["report_hash"]}, signer, auditor)
    _store().update(s["run_id"], status="published")
    return {"status": "published", "result": msg, "history": [{"stage": "publish", "text": f"검증서 발행 {msg['report_id']}"}]}


@node("offer")
def offer(s: S) -> dict:
    ans = interrupt({"stage": "customer", "run_id": s["run_id"], "report_hash": s["report_hash"], "vid": s["vid"],
                     "price": s["listing"]["price"], "amount": settings.deposit_won})
    return {"deal_decision": ans, "history": [{"stage": "customer", "text": f"고객 {ans.get('by', '')} {ans.get('action')}"}]}


def after_offer(s: S) -> str:
    return "reserve" if s["deal_decision"].get("action") == "reserve" else "decline"


@node("reserve")
def reserve(s: S) -> dict:
    """예약 saga(Day075): ① 좌석 잡아 두기 ② 예약금 결제 ③ 예약 확정서. 뒤 단계가 실패하면 앞 단계를 거꾸로 보상한다."""
    tok = APPROVAL_TOKENS.pop(s["run_id"], "")
    rid, vid, price, amount = s["run_id"], s["vid"], s["listing"]["price"], settings.deposit_won
    steps, done = [], {}

    def call(tool: str, args: dict) -> dict:
        r = gateway().call(tok, f"commerce.{tool}", args, run_id=rid)
        steps.append({"step": tool, "ok": not r.get("error"), "detail": r.get("message") or next((r[k] for k in r if k.endswith("_id")), "")})
        return r

    def compensate(reason: str) -> None:
        if "payment" in done:
            call("refund_deposit", {"payment_id": done["payment"], "reason": reason})
        if "hold" in done:
            call("release_hold", {"hold_id": done["hold"], "reason": reason})

    try:
        h = call("hold_vehicle", {"run_id": rid, "vid": vid, "price": price})
        if h.get("error"):
            raise RuntimeError(h["message"])
        done["hold"] = h["hold_id"]
        p = call("charge_deposit", {"run_id": rid, "customer_id": s["customer_id"], "vid": vid, "amount": amount, "report_hash": s["report_hash"]})
        done["payment"] = p["payment_id"]
        c = call("issue_contract", {"run_id": rid, "vid": vid, "hold_id": done["hold"], "payment_id": done["payment"]})
        if c.get("error"):
            raise RuntimeError(c["message"])
        deal = {"status": "reserved", "hold_id": done["hold"], "until": h["until"], "payment_id": done["payment"], "amount": amount,
                "contract_id": c["contract_id"], "steps": steps}
        status, text = "reserved", f"예약 완료 {c['contract_id']} · {h['until'][5:16].replace('T', ' ')}까지 좌석을 잡아 둠"
    except (RuntimeError, GatewayError) as e:
        why = e.desc if isinstance(e, GatewayError) else str(e)
        compensate(f"예약 실패: {why}")
        deal = {"status": "reserve_failed", "error": why, "steps": steps, "compensated": bool(done)}
        status, text = "reserve_failed", f"예약 실패 — {why}" + (" · 결제·잡아 두기 보상 완료" if done else "")
    _store().save_deal(rid, s["customer_id"], vid, status, deal)
    _store().update(rid, status=status)
    return {"status": status, "deal": deal, "history": [{"stage": "reserve", "text": text}]}


@node("decline")
def decline(s: S) -> dict:
    _store().update(s["run_id"], status="declined")
    return {"status": "declined", "history": [{"stage": "decline", "text": "고객이 예약을 미룸"}]}


@node("archive")
def archive(s: S) -> dict:
    dec = s.get("audit_decision") or s.get("sign_decision") or {}
    _store().update(s["run_id"], status="rejected")
    _store().add_feedback(s["run_id"], s["customer_id"], dec.get("by", ""), "reject", 0.0, dec.get("comment", ""))
    return {"status": "rejected", "history": [{"stage": "archive", "text": f"반려 — {dec.get('comment', '')}"}]}


def build(checkpointer):
    g = StateGraph(S)
    for name, fn in (("plan", plan), ("inspector", inspector), ("historian", historian), ("appraiser", appraiser), ("partner", partner),
                     ("judge", judge), ("writer", writer), ("critic", critic), ("sign", sign), ("apply_edit", apply_edit),
                     ("request_revision", request_revision), ("audit", audit), ("publish", publish), ("offer", offer),
                     ("reserve", reserve), ("decline", decline), ("archive", archive)):
        g.add_node(name, fn)
    g.add_edge(START, "plan")
    g.add_conditional_edges("plan", fan_out, ["inspector", "historian", "appraiser", "partner"])
    for n in ("inspector", "historian", "appraiser", "partner"):
        g.add_edge(n, "judge")
    g.add_edge("judge", "writer")
    g.add_edge("writer", "critic")
    g.add_conditional_edges("critic", lambda s: "writer" if s["route"] == "revise" else "sign", ["writer", "sign"])
    g.add_conditional_edges("sign", after_sign, ["publish", "audit", "apply_edit", "request_revision", "archive"])
    g.add_edge("apply_edit", "critic")
    g.add_edge("request_revision", "writer")
    g.add_conditional_edges("audit", after_audit, ["publish", "archive"])
    g.add_conditional_edges("publish", lambda s: "offer" if s["status"] == "published" else END, ["offer", END])
    g.add_conditional_edges("offer", after_offer, ["reserve", "decline"])
    g.add_edge("reserve", END)
    g.add_edge("decline", END)
    g.add_edge("archive", END)
    return g.compile(checkpointer=checkpointer)


def appraiser_for(vid: str) -> str:
    return appraiser_of(vid)
