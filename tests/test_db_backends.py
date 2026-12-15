"""선택형 클라우드 DB 백엔드 — 기본 파일/메모리 fallback, PostgreSQL 왕복, Redis·Neo4j 연결 규칙.

실제 PostgreSQL 주소는 TRIP_TEST_POSTGRES_URL로 줄 수 있다. 주소가 없으면 선택 설치된 pgserver로 임시 Postgres를
띄우고, 둘 다 없으면 실DB 테스트만 건너뛴다. Redis·Neo4j 실제 왕복도 환경 변수가 있을 때만 실행한다.
"""
import json
import os
import uuid

import pytest

from app.agents.store import Store, make_store
from app.cache import CacheBackend
from app.db import backend_info, canonical_event_key, connect_postgres, normalize_database_url
from app.graph.cypher import TEMPLATES
from app.graph.neo4j_store import cypher_for_neo4j
from app.mcp.commerce_store import JsonlCommerceStore, PostgresCommerceStore, event_parts, make_commerce_store
from app.migrate_postgres import migrate, read_source

PG_URL = os.environ.get("TRIP_TEST_POSTGRES_URL", "")
REDIS_URL = os.environ.get("TRIP_TEST_REDIS_URL", "")
NEO4J_TEST = all(os.environ.get(k) for k in ("TRIP_TEST_NEO4J_URI", "TRIP_TEST_NEO4J_USERNAME", "TRIP_TEST_NEO4J_PASSWORD"))


@pytest.fixture(scope="module")
def pg_url(tmp_path_factory):
    """실DB 주소를 준다. 환경변수가 없으면 선택 설치된 pgserver로 임시 Postgres를 띄운다."""
    if PG_URL:
        yield PG_URL
        return
    pgserver = pytest.importorskip("pgserver", reason="TRIP_TEST_POSTGRES_URL 또는 pgserver가 없으면 실제 Postgres 왕복은 건너뜀")
    pgdata = tmp_path_factory.mktemp("pgserver") / "data"
    server = pgserver.get_server(pgdata, cleanup_mode="delete")
    yield server.get_uri("postgres")
    server.cleanup()


def make_file_state(state):
    state.mkdir(parents=True)
    store = Store(path=state / "app.sqlite", database_url="")
    run_id = "VD-PGTEST-" + uuid.uuid4().hex[:8].upper()
    store.create(run_id, "C101", "TP-1012", "kim.plan", "request", "tester")
    store.update(run_id, status="pending_appraiser", headline="테스트", verdict="조건부 추천", score=87, log=[{"stage": "judge"}])
    store.save_report("RPT-T-" + run_id[-8:], run_id, "C101", "TP-1012", "2027-06-22T10:00:00", {"headline": "테스트"}, "kim.plan")
    store.save_deal(run_id, "C101", "TP-1012", "reserved", {"contract_id": "CTR-T", "amount": 100000})
    store.add_sharing(run_id, "C101", "yeoyucapital", "여유캐피탈", "할부 견적", ["credit_band"], "completed")
    tid = store.add_ticket("C101", "검증 문의", [{"role": "user", "text": "질문"}])
    store.close_ticket(tid, "처리 완료", "lee.cs")
    store.add_feedback(run_id, "C101", "gaon", "thumbs", 1.0, "좋아요")
    store.mark_job("job:" + run_id, run_id)
    pay = {"payment_id": "PAY-T-" + run_id[-8:], "run_id": run_id, "customer_id": "C101", "vid": "TP-1012",
           "amount": 100000, "at": "2027-06-22T09:00:00"}
    JsonlCommerceStore(state).append("payments", pay)
    return run_id


def test_file_backend_is_default_without_database_url(tmp_path):
    store = Store(path=tmp_path / "app.sqlite", database_url="")
    assert not store.pg and store.path == tmp_path / "app.sqlite"
    commerce = JsonlCommerceStore(tmp_path)
    assert commerce.backend == "jsonl" and commerce.read("payments") == []
    from app.config import settings
    from app.main import _persistence
    ps = _persistence()
    pg_mode = bool(settings.database_url)
    assert ps["postgres"]["configured"] is pg_mode
    assert ps["postgres"]["ledger"] == ("postgres" if pg_mode else "sqlite")
    assert ps["postgres"]["commerce"] == ("postgres" if pg_mode else "jsonl")
    assert ps["postgres"]["checkpoint"] == ("PostgresSaver" if pg_mode else "SqliteSaver")
    assert ps["cache"]["backend"] == "memory" and ps["graph"]["backend"] == "memory"


def test_unreachable_postgres_falls_back_to_files(monkeypatch, tmp_path):
    def boom(*args, **kwargs):
        raise ConnectionError("postgres down")
    monkeypatch.setattr("app.agents.store.connect_postgres", boom)
    monkeypatch.setattr("app.mcp.commerce_store.connect_postgres", boom)
    dead = "postgresql://nobody@db.example/none"
    store = make_store(database_url=dead, path=tmp_path / "app.sqlite")
    assert store.backend == "sqlite"
    store.create("VD-DEAD", "C101", "TP-1012", "kim.plan", "request", "pytest")
    assert store.get("VD-DEAD")["run_id"] == "VD-DEAD"
    commerce = make_commerce_store(database_url=dead, state_dir=tmp_path)
    assert commerce.backend == "jsonl"
    commerce.append("payments", {"payment_id": "PAY-DEAD", "run_id": "VD-DEAD", "amount": 1})
    assert commerce.first("payments", "run_id", "VD-DEAD")["payment_id"] == "PAY-DEAD"


def test_postgres_checkpoint_factory_falls_back(monkeypatch):
    import psycopg
    monkeypatch.setattr(psycopg, "connect", lambda *args, **kwargs: (_ for _ in ()).throw(ConnectionError("postgres down")))
    from app.agents.runner import _make_checkpointer
    from app.config import settings
    original = settings.database_url
    object.__setattr__(settings, "database_url", "postgresql://nobody@db.example/none")
    try:
        assert type(_make_checkpointer()).__name__ == "SqliteSaver"
    finally:
        object.__setattr__(settings, "database_url", original)


def test_event_key_and_parts_are_deterministic():
    rec = {"run_id": "VD-1", "payment_id": "PAY-1", "amount": 100000, "at": "2027-06-22T09:00:00"}
    assert canonical_event_key(rec) == canonical_event_key(dict(reversed(list(rec.items()))))
    part = event_parts("payments", rec)
    assert part["record_id"] == "PAY-1" and part["subject_id"] is None and part["recorded_at"] == rec["at"]
    refund = event_parts("refunds", {"refund_id": "RFD-1", "payment_id": "PAY-1", "run_id": "VD-1", "amount": 100000})
    assert refund["record_id"] == "RFD-1" and refund["subject_id"] == "PAY-1"
    published = event_parts("published", {"report_id": "RPT-1", "run_id": "VD-1", "published_at": "2027-06-22T10:00:00"})
    assert published["record_id"] == "RPT-1" and published["recorded_at"] == "2027-06-22T10:00:00"
    with pytest.raises(ValueError):
        event_parts("unknown", rec)


def test_backend_info_never_exposes_password():
    info = backend_info("postgresql://trippick:secret-password@db.example:5432/trippick")
    assert info["postgres"] and info["host"] == "db.example" and info["database"] == "trippick"
    assert "secret-password" not in json.dumps(info)
    assert normalize_database_url("postgres://u:p@h/db") == "postgresql://u:p@h/db"
    assert normalize_database_url("postgresql+psycopg://u:p@h/db") == "postgresql://u:p@h/db"


def test_read_source_extracts_sqlite_and_jsonl(tmp_path):
    state = tmp_path / "2027-06-22"
    run_id = make_file_state(state)
    src = read_source(state)
    assert [r["run_id"] for r in src["core"]["runs"]] == [run_id]
    assert src["core"]["reports"][0]["run_id"] == run_id and src["core"]["tickets"][0]["status"] == "closed"
    assert src["core"]["deals"][0]["detail"]
    assert src["core"]["feedback"][0]["user"] == "gaon"
    assert src["commerce"]["payments"][0]["run_id"] == run_id


def test_cache_backend_memory_roundtrip():
    b = CacheBackend("")
    assert b.info()["backend"] == "memory" and not b.info()["configured"]
    b.set_json("trippick:test:value", {"a": 1}, ttl=10)
    assert b.get_json("trippick:test:value") == {"a": 1}
    for n in range(3):
        b.append_list("trippick:test:list", {"n": n}, ttl=10, max_len=2)
    assert b.get_list("trippick:test:list") == [{"n": 1}, {"n": 2}]
    b.delete_prefix("trippick:test:")
    assert b.get_json("trippick:test:value") is None and b.get_list("trippick:test:list") == []


def test_cache_backend_redis_commands_roundtrip_with_fakeredis():
    fakeredis = pytest.importorskip("fakeredis", reason="fakeredis가 없으면 Redis 명령 왕복은 건너뜀(개발 로컬 검증용)")
    b = CacheBackend("")
    b._redis = fakeredis.FakeStrictRedis(decode_responses=True)
    b.configured = True
    b.url = "rediss://default:secret@example.upstash.io:6379"
    assert b.info()["backend"] == "redis"
    b.set_json("trippick:test:value", {"a": 1}, ttl=10)
    assert b.get_json("trippick:test:value") == {"a": 1}
    for n in range(3):
        b.append_list("trippick:test:list", {"n": n}, ttl=10, max_len=2)
    assert b.get_list("trippick:test:list") == [{"n": 1}, {"n": 2}]       # RPUSH+LTRIM 경로
    b.set_list("trippick:test:list", [{"n": 9}], ttl=10)
    assert b.get_list("trippick:test:list") == [{"n": 9}]
    b.delete_prefix("trippick:test:")
    assert b.get_json("trippick:test:value") is None and b.get_list("trippick:test:list") == []


@pytest.mark.skipif(not REDIS_URL, reason="TRIP_TEST_REDIS_URL이 없으면 실제 Redis 왕복은 건너뜀")
def test_redis_roundtrip_when_configured():
    b = CacheBackend(REDIS_URL)
    assert b.info()["backend"] == "redis"
    key = "trippick:test:" + uuid.uuid4().hex[:8]
    try:
        b.set_json(key, {"ok": True}, ttl=30)
        assert b.get_json(key) == {"ok": True}
    finally:
        b.delete_prefix(key)


def test_neo4j_cypher_rewrite_adds_path_and_permission():
    q = cypher_for_neo4j(TEMPLATES["vehicle_recalls"], "public")
    assert q.startswith("MATCH path =") and "relationships(path) AS _rels" in q and "nodes(path) AS _nodes" in q
    assert "node.scope = $scope" in q and "rel.scope = $scope" in q       # 한 Neo4j DB를 다른 용도와 나눠 쓰는 경계
    assert "coalesce(rel.class_rank, 2) <= $max_rank" in q
    pending = cypher_for_neo4j(TEMPLATES["pending_recalls"], "internal")
    assert "NOT EXISTS { MATCH (v)-[tp_done_rel:ALERT_DONE]->(r)" in pending
    assert "tp_done_rel.scope = $scope" in pending and "ORDER BY v.id LIMIT 20" in pending


@pytest.mark.skipif(not NEO4J_TEST, reason="TRIP_TEST_NEO4J_* 가 없으면 실제 Neo4j 왕복은 건너뜀")
def test_neo4j_roundtrip_when_configured():
    from app.graph.neo4j_store import Neo4jBackend
    from app.graph.store import build_graph
    from app.lake.runtime import lake

    scope = "trippick-test-" + uuid.uuid4().hex[:8]
    backend = Neo4jBackend(os.environ["TRIP_TEST_NEO4J_URI"], os.environ["TRIP_TEST_NEO4J_USERNAME"],
                           os.environ["TRIP_TEST_NEO4J_PASSWORD"], os.environ.get("TRIP_TEST_NEO4J_DATABASE", "neo4j"), scope)
    try:
        graph = build_graph(lake().chunks)
        backend.sync(graph)
        rows, evidence, paths, _ = backend.execute(TEMPLATES["vehicle_recalls"], {"vid": "TP-1012"}, "public",
                                                   ["v.id", "m.name", "v.year", "r.id", "r.part"])
        assert rows and rows[0]["r.id"] == "TA-2026-032" and evidence[0] and paths[0]
    finally:
        with backend.driver.session(database=backend.database) as session:
            session.run("MATCH ()-[r]->() WHERE r.scope = $scope DELETE r", scope=scope).consume()
            session.run("MATCH (n) WHERE n.scope = $scope DELETE n", scope=scope).consume()
        backend.close()


def test_postgres_checkpoint_factory_uses_postgres(pg_url):
    from app.agents.runner import _make_checkpointer
    from app.config import settings
    original = settings.database_url
    object.__setattr__(settings, "database_url", pg_url)
    try:
        assert type(_make_checkpointer()).__name__ == "PostgresSaver"
    finally:
        object.__setattr__(settings, "database_url", original)


def test_postgres_store_and_commerce_roundtrip(pg_url):
    suffix = uuid.uuid4().hex[:8].upper()
    run_id = "VD-PG-" + suffix
    store = Store(database_url=pg_url)
    store.create(run_id, "C101", "TP-1012", "kim.plan", "request", "pytest")
    store.update(run_id, status="pending_appraiser", log=[{"stage": "judge", "text": "postgres"}])
    row = store.get(run_id)
    assert row["status"] == "pending_appraiser" and row["log"][0]["stage"] == "judge"
    store.save_report("RPT-PG-" + suffix, run_id, "C101", "TP-1012", "2027-06-22T10:00:00", {"headline": "postgres"}, "kim.plan")
    assert store.report_for(run_id)["report"]["headline"] == "postgres"
    store.save_deal(run_id, "C101", "TP-1012", "reserved", {"contract_id": "CTR-PG-" + suffix, "amount": 100000})
    assert store.deals("C101")[0]["detail"]["amount"] == 100000
    store.add_sharing(run_id, "C101", "yeoyucapital", "여유캐피탈", "할부 견적", ["credit_band"], "completed")
    assert store.sharing("C101")[0]["fields"] == ["credit_band"]
    tid = store.add_ticket("C101", "postgres", [{"role": "user", "text": "질문"}])
    store.close_ticket(tid, "완료", "lee.cs")
    assert next(t for t in store.tickets() if t["id"] == tid)["status"] == "closed"
    store.add_feedback(run_id, "C101", "gaon", "thumbs", 1.0, "")
    store.mark_job("pg:" + run_id, run_id)
    assert store.job_done("pg:" + run_id) == run_id

    commerce = PostgresCommerceStore(pg_url)
    hold = {"hold_id": "HLD-PG-" + suffix, "run_id": run_id, "vid": "TP-1012", "price": 100, "until": "2027-06-24T09:00",
            "at": "2027-06-22T08:00:00"}
    assert commerce.append("holds", hold) == hold
    pay = {"payment_id": "PAY-PG-" + suffix, "run_id": run_id, "customer_id": "C101", "vid": "TP-1012",
           "amount": 100000, "at": "2027-06-22T09:00:00"}
    assert commerce.append("payments", pay) == pay
    assert commerce.first("payments", "run_id", run_id)["payment_id"] == pay["payment_id"]
    assert commerce.first("payments", "payment_id", pay["payment_id"])["run_id"] == run_id
    assert commerce.append("payments", pay)["duplicate"]
    retry = pay | {"at": "2027-06-22T09:00:01"}       # payload는 달라도 run_id 자연키가 같으면 멱등 재시도다
    assert commerce.append("payments", retry)["duplicate"]
    pub = {"report_id": "RPT-PG-" + suffix, "run_id": run_id, "customer_id": "C101", "vid": "TP-1012",
           "report_hash": "h", "title": "postgres", "published_at": "2027-06-22T10:00:00"}
    assert commerce.append("published", pub) == pub
    contract = {"contract_id": "CTR-PG-" + suffix, "run_id": run_id, "vid": "TP-1012", "hold_id": hold["hold_id"],
                "payment_id": pay["payment_id"], "at": "2027-06-22T10:30:00"}
    assert commerce.append("contracts", contract) == contract
    ref = {"payment_id": pay["payment_id"], "run_id": run_id, "amount": 100000, "reason": "테스트", "at": "2027-06-22T11:00:00",
           "refund_id": "RFD-PG-" + suffix}
    assert commerce.append("refunds", ref) == ref
    rows = commerce.read("holds")
    rows[0]["released"] = "테스트"
    commerce.rewrite("holds", rows)
    assert commerce.first("holds", "hold_id", hold["hold_id"])["released"] == "테스트"
    assert any(p["run_id"] == run_id for p in commerce.read("payments"))


def test_file_to_postgres_migration_is_repeatable(tmp_path, pg_url):
    state = tmp_path / "2027-06-22"
    run_id = make_file_state(state)
    first = migrate(state, pg_url)
    second = migrate(state, pg_url)
    assert first["inserted_commerce"]["payments"] == 1
    assert second["inserted_commerce"]["payments"] == 0       # 같은 payload는 event_key로 건너뛴다
    conn = connect_postgres(pg_url)
    try:
        assert conn.execute("SELECT COUNT(*) AS n FROM runs WHERE run_id=%s", (run_id,)).fetchone()["n"] == 1
        assert conn.execute("SELECT COUNT(*) AS n FROM sharing WHERE run_id=%s", (run_id,)).fetchone()["n"] == 1
        assert conn.execute("SELECT COUNT(*) AS n FROM deals WHERE run_id=%s", (run_id,)).fetchone()["n"] == 1
        assert conn.execute("SELECT COUNT(*) AS n FROM commerce_events WHERE run_id=%s AND kind='payments'", (run_id,)).fetchone()["n"] == 1
    finally:
        conn.close()


def test_postgres_backends_recover_after_server_drops_connections(pg_url):
    """Neon 이 유휴 컴퓨트를 멈추며 연결을 끊은 뒤에도 원장·commerce 원장·체크포인터가 다시 접속해야 한다.

    서버 쪽에서 연결을 강제로 끊으므로 pgserver 임시 서버에서만 돌린다(실제 DB 의 다른 세션을 끊지 않게)."""
    if PG_URL:
        pytest.skip("TRIP_TEST_POSTGRES_URL 실DB 에서는 다른 세션을 끊지 않는다")
    import psycopg
    from app.agents.runner import _make_checkpointer
    store, commerce, saver = Store(database_url=pg_url), PostgresCommerceStore(pg_url), _make_checkpointer(pg_url)
    assert type(saver).__name__ == "PostgresSaver"
    run_id = "VD-DROP-" + uuid.uuid4().hex[:8].upper()
    cfg = {"configurable": {"thread_id": run_id, "checkpoint_ns": ""}}
    store.create(run_id, "C101", "TP-1012", "kim.plan", "request", "pytest")
    with psycopg.connect(normalize_database_url(pg_url), autocommit=True) as c:
        c.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE pid <> pg_backend_pid() AND datname = current_database()")
    assert store.get(run_id)["run_id"] == run_id               # 예전에는 OperationalError 가 영구히 났다
    assert commerce.first("payments", "run_id", run_id) is None
    assert saver.get_tuple(cfg) is None
    saver.conn.close()
    store.conn.close()
    commerce.conn.close()
