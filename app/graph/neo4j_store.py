"""Neo4j 백엔드 — 관계 그래프 동기화와 읽기 전용 Cypher 실행. (Day036~038 GraphRAG)

`NEO4J_URI`·`NEO4J_USERNAME`·`NEO4J_PASSWORD`가 모두 있으면 Knowledge Lake 구축 때 그래프를 Neo4j(AuraDB 등)에
다시 쓰고, Text2Cypher 질의를 실제 Neo4j에서 실행한다. 설정이 없으면 기존 인메모리 실행기를 그대로 쓴다.
Neo4j는 원천 데이터에서 다시 만들 수 있는 파생 읽기 모델이므로, 접속 실패 시 서비스를 멈추지 않고 인메모리로 대체한다.
"""
from __future__ import annotations

import re
import time
from urllib.parse import urlsplit

from ..config import settings
from ..domain import CLASS_RANK
from .schema import LABELS, REL_TYPES


def neo4j_configured() -> bool:
    return bool(settings.neo4j_uri or settings.neo4j_password)      # user는 기본값 neo4j 라 설정 여부 판단에 쓰지 않는다


def neo4j_complete() -> bool:
    return bool(settings.neo4j_uri and settings.neo4j_user and settings.neo4j_password)


def _safe_error(e: Exception) -> str:
    return type(e).__name__


class Neo4jBackend:
    def __init__(self, uri: str, user: str, password: str, database: str = "", scope: str = "trippick"):
        try:
            from neo4j import GraphDatabase
        except ImportError as e:
            raise RuntimeError("neo4j 드라이버가 필요합니다 — pip install -r requirements.txt") from e
        self.uri, self.database, self.scope = uri, database, scope
        self.driver = GraphDatabase.driver(uri, auth=(user, password), connection_timeout=3.0, max_transaction_retry_time=1.0)
        self.driver.verify_connectivity()
        self.synced_at = 0.0
        self.error = ""

    def info(self) -> dict:
        u = urlsplit(self.uri)
        return {"backend": "neo4j", "configured": True, "host": u.hostname or "", "scheme": u.scheme,
                "database": self.database, "scope": self.scope, "synced_at": self.synced_at, "degraded": False}

    def close(self) -> None:
        self.driver.close()

    # ------------------------------------------------------------------ 구축(파생 읽기 모델)
    def sync(self, graph) -> None:
        """trippick scope 안의 그래프만 지우고 현재 Knowledge Lake 그래프로 다시 쓴다."""
        nodes_by_label: dict[str, list[dict]] = {label: [] for label in sorted(LABELS)}
        for node in graph.nodes.values():
            rows = nodes_by_label.setdefault(node["label"], [])
            rows.append({"key": node["key"], "props": {"key": node["key"], "scope": self.scope, **node["props"]}})
        edges_by_type: dict[str, list[dict]] = {rel: [] for rel in sorted(REL_TYPES)}
        for e in graph.edges:
            sl, sk = e.src.split(":", 1)
            dl, dk = e.dst.split(":", 1)
            edges_by_type.setdefault(e.type, []).append(
                {"sl": sl, "sk": sk, "dl": dl, "dk": dk, "evidence": e.evidence,
                 "class_rank": CLASS_RANK[graph.visible.get(e.evidence, "restricted")]})

        def work(tx):
            tx.run("MATCH ()-[r]->() WHERE r.scope = $scope DELETE r", scope=self.scope).consume()
            tx.run("MATCH (n) WHERE n.scope = $scope DELETE n", scope=self.scope).consume()
            for label, rows in nodes_by_label.items():
                if not rows or label not in LABELS:
                    continue
                tx.run(f"UNWIND $rows AS row MERGE (n:{label} {{key: row.key, scope: $scope}}) SET n += row.props",
                       rows=rows, scope=self.scope).consume()
            for rel, rows in edges_by_type.items():
                if not rows or rel not in REL_TYPES:
                    continue
                rows = [r for r in rows if r["sl"] in LABELS and r["dl"] in LABELS]
                by_pair: dict[tuple, list[dict]] = {}
                for row in rows:
                    by_pair.setdefault((row["sl"], row["dl"]), []).append(row)
                for (sl, dl), group in by_pair.items():
                    tx.run(f"UNWIND $rows AS row "
                           f"MATCH (a:{sl} {{key: row.sk, scope: $scope}}), (b:{dl} {{key: row.dk, scope: $scope}}) "
                           f"MERGE (a)-[r:{rel} {{evidence: row.evidence, scope: $scope}}]->(b) "
                           "SET r.class_rank = row.class_rank", rows=group, scope=self.scope).consume()

        with self.driver.session(**{"database": self.database} if self.database else {}) as session:
            session.execute_write(work)
        self.synced_at = time.time()
        self.error = ""

    # ------------------------------------------------------------------ 읽기 전용 질의
    def execute(self, cypher: str, params: dict, role: str | None, columns: list[str]) -> tuple[list[dict], list[list[str]], list[list[str]], str]:
        """권한 조건을 넣은 Cypher를 Neo4j에서 실행하고 행·근거·경로를 돌려준다."""
        q = cypher_for_neo4j(cypher, role)
        args = dict(params)
        args["scope"] = self.scope
        if role is not None:
            args["max_rank"] = CLASS_RANK[role]
        rows: list[dict] = []
        evidence: list[list[str]] = []
        paths: list[list[str]] = []
        with self.driver.session(default_access_mode="READ", **{"database": self.database} if self.database else {}) as session:
            result = session.run(q, **args)
            for rec in result:
                row = {c: rec[c] for c in columns if c in rec.keys()}
                rels = rec.get("_rels") or []
                nodes = rec.get("_nodes") or []
                ev = sorted({str(r.get("evidence")) for r in rels if r.get("evidence")})
                path = list(dict.fromkeys(_node_id(n) for n in nodes))
                key = tuple(row.values())
                existing = [tuple(r.values()) for r in rows]
                if key in existing:
                    i = existing.index(key)
                    evidence[i] = sorted(set(evidence[i]) | set(ev))
                else:
                    rows.append(row)
                    evidence.append(ev)
                    paths.append(path)
        return rows, evidence, paths, q


def _node_id(node) -> str:
    labels = sorted(node.labels)
    label = labels[0] if labels else "Node"
    return f"{label}:{node.get('key', '')}"


def cypher_for_neo4j(cypher: str, role: str | None = None) -> str:
    """교육용 템플릿을 Neo4j 실행용으로 바꾼다.

    - `MATCH`를 `MATCH path =`로 바꿔 지나간 관계·노드를 함께 받는다(근거·화면 강조)
    - 역할이 있으면 path의 모든 관계가 근거 청크 분류 등급 안인지 검사한다
    - 부정 경로(ALERT_DONE)도 같은 등급 조건으로 다시 쓴다 — 없는 것처럼 보이면 안 되는 관계가 숨겨지지 않게
    """
    q = re.sub(r"^\s*MATCH\s+", "MATCH path = ", cypher.strip(), count=1, flags=re.I)
    negative_filter = "tp_done_rel.scope = $scope" + (" AND tp_done_rel.class_rank <= $max_rank" if role is not None else "")
    q = q.replace("NOT (v)-[:ALERT_DONE]->(r)",
                  f"NOT EXISTS {{ MATCH (v)-[tp_done_rel:ALERT_DONE]->(r) WHERE {negative_filter} }}")
    rel_filter = "rel.scope = $scope" + (" AND coalesce(rel.class_rank, 2) <= $max_rank" if role is not None else "")
    permission = ("all(node IN nodes(path) WHERE node.scope = $scope) AND "
                  f"all(rel IN relationships(path) WHERE {rel_filter})")
    ret = re.search(r"\s+RETURN\s+", q, flags=re.I)
    if not ret:
        raise ValueError("RETURN 이 없는 Cypher 입니다")
    prefix, suffix = q[:ret.start()], q[ret.start():]
    q = prefix + (" AND " if re.search(r"\s+WHERE\s+", prefix, flags=re.I) else " WHERE ") + permission + suffix
    ret = re.search(r"\s+RETURN\s+", q, flags=re.I)
    if not ret:
        raise ValueError("RETURN 이 없는 Cypher 입니다")
    tail = q[ret.end():]
    end = re.search(r"\s+ORDER\s+BY|\s+LIMIT\s+", tail, flags=re.I)
    insert_at = ret.end() + (end.start() if end else len(tail))
    q = q[:insert_at].rstrip() + ", relationships(path) AS _rels, nodes(path) AS _nodes" + q[insert_at:]
    return q


def attach_neo4j(graph) -> None:
    """설정이 있으면 그래프를 Neo4j에 동기화해 backend를 단다. 실패하면 인메모리 fallback 상태를 기록한다."""
    graph.neo4j = None
    if not neo4j_configured():
        graph.graph_backend = {"backend": "memory", "configured": False, "degraded": False}
        return
    if not neo4j_complete():
        graph.graph_backend = {"backend": "memory", "configured": True, "degraded": True, "error": "incomplete_neo4j_settings"}
        return
    try:
        backend = Neo4jBackend(settings.neo4j_uri, settings.neo4j_user, settings.neo4j_password,
                               settings.neo4j_database, settings.neo4j_scope)
        backend.sync(graph)
        graph.neo4j = backend
        graph.graph_backend = backend.info()
    except Exception as e:
        graph.graph_backend = {"backend": "memory", "configured": True, "degraded": True, "error": _safe_error(e)}
