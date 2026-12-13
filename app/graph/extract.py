"""엔티티·관계 추출기. (Day036 GraphRAG 1)

모의 모드의 추출기는 규칙 기반이다. 문서 종류별로 문장 패턴에서 관계를 뽑고, 근거 청크 id 를 붙인다.
실제 LLM 추출로 바꾸면 이 함수가 '프롬프트 + JSON 출력'으로 대체되고, 그 뒤의 스키마 검증은 그대로 쓴다.

추출 결과는 dict 형태(LLM 이 내놓는 JSON 과 같은 모양)로 돌려주고, store.build_graph 가 pydantic 으로 검증한다.
"""
from __future__ import annotations

import re

from ..domain import MODELS, find_models, find_parts

YEARS_RE = re.compile(r"(\d{4})(?:~(\d{4}))?년 시즌")
DONE_RE = re.compile(r"(TP-\d{4}) (TA-\d{4}-\d{3}) 경보 조치 완료")
NEW_PRICE_RE = re.compile(r"기준가는 1인 ([\d,]+)만 원")


def extract(chunk) -> dict:
    """청크 하나에서 {nodes, edges} 를 뽑는다. chunk 는 lake.Chunk."""
    nodes, edges = [], []
    ev = chunk.chunk_id
    body = chunk.text

    def node(label, key, **props):
        nodes.append({"label": label, "key": key, "props": props})
        return f"{label}:{key}"

    def edge(t, s, d):
        edges.append({"type": t, "src": s, "dst": d, "evidence": ev})

    if chunk.doc_id == "LST-MASTER":  # 패키지대장 한 행: 패키지 → 상품
        cells = dict(p.split(": ", 1) for p in body.split(" / ") if ": " in p)
        v = node("Package", cells["패키지ID"], id=cells["패키지ID"], year=int(cells["시즌연도"]), km=int(cells["총이동거리(km)"]),
                 accident=cells["위험판정"], branch=cells["지점"], price=int(cells["1인가(만원)"]))
        edge("IS_PRODUCT", v, node("Product", cells["상품"], name=cells["상품"]))

    elif chunk.doc_id == "SPEC-MODELS":  # 제원: 상품 → 공급사, 상품 → 구성요소
        for name in find_models(chunk.heading):
            maker = MODELS[name][0]
            price = NEW_PRICE_RE.search(body)
            m = node("Product", name, name=name, **({"new_price": int(price.group(1).replace(",", ""))} if price else {}))
            edge("SUPPLIED_BY", m, node("Supplier", maker, name=maker))
            if "주요 구성요소" in body:
                for part in find_parts(body.split("주요 구성요소", 1)[1]):
                    edge("HAS_COMPONENT", m, node("Component", part, name=part))

    elif chunk.doc_id == "RCL-NOTICE" and (rid := re.match(r"(TA-\d{4}-\d{3})", chunk.heading)):
        rid = rid.group(1)
        years = YEARS_RE.search(body)
        parts = find_parts(chunk.heading)
        props = {"id": rid}
        if years:
            props.update(year_from=int(years.group(1)), year_to=int(years.group(2) or years.group(1)))
        if parts:
            props["part"] = parts[0]
        r = node("Alert", rid, **props)
        for name in find_models(chunk.heading):
            edge("AFFECTS", r, node("Product", name, name=name))
        for part in parts:
            edge("TARGETS", r, node("Component", part, name=part))

    elif chunk.doc_id == "MNT-HISTORY":
        for vid, rid in DONE_RE.findall(body):
            edge("ALERT_DONE", node("Package", vid, id=vid), node("Alert", rid, id=rid))

    # 스키마 밖 항목 — LLM 추출에서 실제로 자주 생기는 실수를 일부러 섞어 검증 층을 시연한다
    if chunk.doc_id == "CS-LOG" and (m := re.match(r"(\w+) 고객 상담", chunk.heading)):
        for vid in re.findall(r"TP-\d{4}", body):
            edges.append({"type": "INTERESTED_IN", "src": f"Customer:{m.group(1)}", "dst": f"Package:{vid}", "evidence": ev})
    if chunk.doc_id == "QA-AUDIT" and "지점" in body:
        nodes.append({"label": "Branch", "key": "수원 지점", "props": {}})
    return {"nodes": nodes, "edges": edges}
