"""Text2Cypher + 읽기 전용 Cypher 부분집합 실행기. (Day037 GraphRAG 2, Day005 과도한 권한 방지)

흐름: 질문 → 의도 분류 → Cypher 템플릿 선택(+매개변수) → 안전 검사 → 실행 → 행마다 근거 청크 id

- 템플릿 방식은 가장 안전한 Text2Cypher 다. LLM 이 Cypher 를 자유 생성하게 하더라도
  validate() 를 반드시 통과해야 실행된다(쓰기 절 금지, 스키마 밖 라벨·관계 금지, LIMIT 필수).
- 실행기는 MATCH 경로 · WHERE(비교, AND, NOT 경로) · RETURN · ORDER BY · LIMIT 만 지원하는
  교육용 부분집합이다. 문법은 표준 Cypher 라서 같은 질의를 Neo4j 에 그대로 보낼 수 있다.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..domain import find_models, find_parts, find_recalls, find_vehicles
from .schema import LABELS, REL_TYPES
from .store import KnowledgeGraph

# ---------------------------------------------------------------- 템플릿
RECALL_MATCH = "WHERE v.year >= r.year_from AND v.year <= r.year_to"
TEMPLATES = {
    "vehicle_recalls": ("MATCH (v:Package {id: $vid})-[:IS_PRODUCT]->(m:Product)<-[:AFFECTS]-(r:Alert) "
                        f"{RECALL_MATCH} RETURN v.id, m.name, v.year, r.id, r.part LIMIT 10"),
    "vehicle_recalls_done": "MATCH (v:Package {id: $vid})-[:ALERT_DONE]->(r:Alert) RETURN v.id, r.id LIMIT 10",
    "pending_recalls": ("MATCH (v:Package)-[:IS_PRODUCT]->(m:Product)<-[:AFFECTS]-(r:Alert) "
                        f"{RECALL_MATCH} AND NOT (v)-[:ALERT_DONE]->(r) "
                        "RETURN v.id, m.name, v.year, r.id, r.part ORDER BY v.id LIMIT 20"),
    "recall_vehicles": ("MATCH (r:Alert {id: $rid})-[:AFFECTS]->(m:Product)<-[:IS_PRODUCT]-(v:Package) "
                        f"{RECALL_MATCH} RETURN r.id, v.id, m.name, v.year ORDER BY v.id LIMIT 20"),
    "part_recalls": ("MATCH (p:Component {name: $part})<-[:TARGETS]-(r:Alert)-[:AFFECTS]->(m:Product) "
                     "RETURN p.name, r.id, m.name, r.year_from, r.year_to ORDER BY r.id LIMIT 10"),
    "model_parts": "MATCH (m:Product {name: $model})-[:HAS_COMPONENT]->(p:Component) RETURN m.name, p.name LIMIT 20",
    "model_vehicles": ("MATCH (m:Product {name: $model})<-[:IS_PRODUCT]-(v:Package) "
                       "RETURN m.name, v.id, v.year, v.km, v.price ORDER BY v.id LIMIT 20"),
}


def text2cypher(question: str) -> list[tuple[str, str, dict]]:
    """질문 → [(의도, Cypher, 매개변수), ...]. 해당하는 의도가 없으면 빈 목록(→ 일반 검색으로 진행)."""
    q = question.replace(" ", "")
    vids, rids, models, parts = find_vehicles(question), find_recalls(question), find_models(question), find_parts(question)
    if rids and re.search(r"패키지|상품|여행|대상", q) and not vids:
        return [("recall_vehicles", TEMPLATES["recall_vehicles"], {"rid": rids[0]})]
    if "경보" in q or "여행경보" in q or "무상조치" in q:
        if vids:
            return [("vehicle_recalls", TEMPLATES["vehicle_recalls"], {"vid": vids[0]}),
                    ("vehicle_recalls_done", TEMPLATES["vehicle_recalls_done"], {"vid": vids[0]})]
        if re.search(r"미조치|안된|안 된|조치안|남은", question.replace(" ", "")) and re.search(r"패키지|상품|여행", q):
            return [("pending_recalls", TEMPLATES["pending_recalls"], {})]
        if parts and not models:
            return [("part_recalls", TEMPLATES["part_recalls"], {"part": parts[0]})]
    if models and "구성요소" in q and "경보" not in q:
        return [("model_parts", TEMPLATES["model_parts"], {"model": models[0]})]
    if models and re.search(r"패키지(목록|은|있|몇|전체)|패키지$|상품(목록|은|있|몇)", q):
        return [("model_vehicles", TEMPLATES["model_vehicles"], {"model": models[0]})]
    return []


# ---------------------------------------------------------------- 안전 검사
WRITE = re.compile(r"\b(CREATE|MERGE|DELETE|DETACH|SET|REMOVE|DROP|LOAD\s+CSV|CALL|FOREACH)\b", re.I)


def validate(q: str, max_limit: int = 50) -> list[str]:
    problems = []
    if WRITE.search(q):
        problems.append("쓰기·관리 명령은 실행할 수 없습니다")
    problems += [f"스키마에 없는 라벨: {l}" for l in re.findall(r"\(\w*:(\w+)", q) if l not in LABELS]
    problems += [f"스키마에 없는 관계: {r}" for r in re.findall(r"\[:(\w+)\]", q) if r not in REL_TYPES]
    m = re.search(r"\bLIMIT\s+(\d+)\s*;?\s*$", q, re.I)
    if not m:
        problems.append("LIMIT 이 필요합니다")
    elif int(m.group(1)) > max_limit:
        problems.append(f"LIMIT 은 {max_limit} 이하여야 합니다")
    return problems


# ---------------------------------------------------------------- 파서
QUERY_RE = re.compile(r"^\s*MATCH\s+(?P<pattern>.+?)(?:\s+WHERE\s+(?P<where>.+?))?\s+RETURN\s+(?P<ret>.+?)"
                      r"(?:\s+ORDER\s+BY\s+(?P<order>[\w.]+)(?:\s+(?P<dir>ASC|DESC))?)?\s+LIMIT\s+(?P<limit>\d+)\s*;?\s*$",
                      re.I | re.S)
NODE_RE = re.compile(r"\((\w*)(?::(\w+))?\s*(?:\{([^}]*)\})?\)")
REL_RE = re.compile(r"(<-|-)\[:(\w+)\](->|-)")
NOT_PATH_RE = re.compile(r"^NOT\s+\((\w+)\)(<-|-)\[:(\w+)\](->|-)\((\w+)\)$", re.I)
COND_RE = re.compile(r"^(\w+)\.(\w+)\s*(>=|<=|<>|=|<|>)\s*(.+)$")


@dataclass
class Step:
    var: str
    label: str | None
    props: dict
    rel: str | None = None       # 앞 노드에서 이 노드로 오는 관계
    forward: bool = True         # True: (앞)-[]->(이 노드), False: (앞)<-[]-(이 노드)


@dataclass
class QueryResult:
    cypher: str
    columns: list[str]
    rows: list[dict] = field(default_factory=list)
    evidence: list[list[str]] = field(default_factory=list)  # 행마다 근거 청크 id
    paths: list[list[str]] = field(default_factory=list)     # 행마다 지나간 노드 id (화면 강조용)
    error: str | None = None


def _value(raw: str, params: dict):
    raw = raw.strip()
    if raw.startswith("$"):
        return params[raw[1:]]
    if raw[:1] in "'\"":
        return raw[1:-1]
    return int(raw) if re.fullmatch(r"-?\d+", raw) else raw


def _parse_pattern(text: str, params: dict) -> list[Step]:
    steps, pos = [], 0
    text = text.strip()
    while pos < len(text):
        if steps:
            r = REL_RE.match(text, pos)
            if not r:
                raise ValueError(f"관계 구문 오류: {text[pos:pos + 20]}")
            rel, forward = r.group(2), r.group(3) == "->"
            pos = r.end()
        else:
            rel, forward = None, True
        n = NODE_RE.match(text, pos)
        if not n:
            raise ValueError(f"노드 구문 오류: {text[pos:pos + 20]}")
        props = {}
        if n.group(3):
            for kv in n.group(3).split(","):
                k, v = kv.split(":", 1)
                props[k.strip()] = _value(v, params)
        steps.append(Step(n.group(1), n.group(2), props, rel, forward))
        pos = n.end()
    return steps


def _prop(graph: KnowledgeGraph, nid: str, name: str):
    n = graph.nodes[nid]
    return n["key"] if name == "key" else n["props"].get(name)


def run(graph: KnowledgeGraph, cypher: str, params: dict | None = None, role: str | None = None) -> QueryResult:
    params = params or {}
    m = QUERY_RE.match(cypher)
    cols = [c.strip() for c in m.group("ret").split(",")] if m else []
    res = QueryResult(cypher, [c.split(" AS ")[-1].strip() for c in cols])
    if problems := validate(cypher):
        res.error = "; ".join(problems)
        return res
    if not m:
        res.error = "지원하지 않는 Cypher 형태입니다 (MATCH … RETURN … LIMIT n)"
        return res
    neo = getattr(graph, "neo4j", None)
    if neo:
        try:
            res.rows, res.evidence, res.paths, _ = neo.execute(cypher, params, role, res.columns)
            return res
        except Exception as e:
            neo.error = type(e).__name__       # 파생 읽기 모델이므로 아래 인메모리 실행기로 계속 답한다
            if hasattr(graph, "graph_backend"):
                graph.graph_backend |= {"backend": "memory", "degraded": True, "error": neo.error}
    try:
        steps = _parse_pattern(m.group("pattern"), params)
    except (ValueError, KeyError) as e:
        res.error = str(e)
        return res
    edges = graph.edges_for(role)
    out_idx: dict[tuple, list] = {}
    for e in edges:
        out_idx.setdefault((e.src, e.type), []).append(e)
        out_idx.setdefault((e.dst, f"<{e.type}"), []).append(e)

    def node_ok(nid: str, st: Step) -> bool:
        node = graph.nodes.get(nid)
        if not node or (st.label and node["label"] != st.label):
            return False
        return all(_prop(graph, nid, k) == v for k, v in st.props.items())

    matches: list[tuple[dict, list]] = []

    def walk(i: int, bound: dict, used: list):
        if i == len(steps):
            matches.append((dict(bound), list(used)))
            return
        st = steps[i]
        prev = bound[steps[i - 1].var]
        key = (prev, st.rel) if st.forward else (prev, f"<{st.rel}")
        for e in out_idx.get(key, []):
            nxt = e.dst if st.forward else e.src
            if st.var in bound and bound[st.var] != nxt:
                continue
            if not node_ok(nxt, st):
                continue
            had = st.var in bound
            bound[st.var] = nxt
            walk(i + 1, bound, used + [e])
            if not had:
                bound.pop(st.var)

    first = steps[0]
    for nid in graph.nodes:
        if node_ok(nid, first):
            walk(1, {first.var: nid}, [])

    conds = [c.strip() for c in re.split(r"\s+AND\s+", m.group("where") or "", flags=re.I) if c.strip()]

    def holds(bound: dict, cond: str) -> bool:
        if nm := NOT_PATH_RE.match(cond):
            a, left, rel, right, b = nm.groups()
            src, dst = (bound[a], bound[b]) if right == "->" else (bound[b], bound[a])
            return not any(e.src == src and e.dst == dst and e.type == rel for e in edges)
        cm = COND_RE.match(cond)
        if not cm:
            raise ValueError(f"지원하지 않는 조건: {cond}")
        left = _prop(graph, bound[cm.group(1)], cm.group(2))
        rhs = cm.group(4).strip()
        right = _prop(graph, bound[rhs.split(".")[0]], rhs.split(".")[1]) if re.fullmatch(r"\w+\.\w+", rhs) else _value(rhs, params)
        if left is None or right is None:
            return False
        op = cm.group(3)
        return {"=": left == right, "<>": left != right, ">=": left >= right, "<=": left <= right,
                ">": left > right, "<": left < right}[op]

    try:
        kept = [(b, u) for b, u in matches if all(holds(b, c) for c in conds)]
    except (ValueError, KeyError, TypeError) as e:
        res.error = str(e)
        return res
    for bound, used in kept:
        row = {}
        for c, name in zip(cols, res.columns):
            var, prop = c.split(" AS ")[0].strip().split(".")
            row[name] = _prop(graph, bound[var], prop)
        k = tuple(row.values())
        if k not in {tuple(r.values()) for r in res.rows}:
            res.rows.append(row)
            res.evidence.append(sorted({e.evidence for e in used}))
            res.paths.append(list(dict.fromkeys(bound.values())))
        else:  # 같은 행이 다른 근거로 또 나오면 근거만 합친다
            j = [tuple(r.values()) for r in res.rows].index(k)
            res.evidence[j] = sorted(set(res.evidence[j]) | {e.evidence for e in used})
    if m.group("order"):
        var_prop = m.group("order")
        name = next((n for c, n in zip(cols, res.columns) if c.split(" AS ")[0].strip() == var_prop), None)
        if name:
            order = sorted(range(len(res.rows)), key=lambda i: (res.rows[i][name] is None, res.rows[i][name]),
                           reverse=(m.group("dir") or "").upper() == "DESC")
            res.rows, res.evidence, res.paths = ([res.rows[i] for i in order], [res.evidence[i] for i in order],
                                                 [res.paths[i] for i in order])
    limit = int(m.group("limit"))
    res.rows, res.evidence, res.paths = res.rows[:limit], res.evidence[:limit], res.paths[:limit]
    return res

