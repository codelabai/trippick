"""기존 SQLite/JSONL 검증·예약 원장을 PostgreSQL로 이관한다.

실행 예:
  python -m app.migrate_postgres --state-dir data/state/2027-06-22
  python -m app.migrate_postgres --all-state-dirs

이관은 반복 실행해도 안전하다. 실행·검증서·예약 테이블은 자연키 upsert, commerce 이벤트는 payload의
결정적 event_key로 중복을 건너뛴다. 같은 자연키에 다른 내용이 들어오면 Postgres 유니크 제약이
마이그레이션을 실패시켜 조용한 데이터 덮어쓰기를 막는다.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path

from psycopg.types.json import Jsonb

from .config import ROOT, settings
from .db import backend_info, connect_postgres
from .mcp.commerce_store import KINDS, event_parts

CORE_TABLES = ("runs", "reports", "deals", "sharing", "tickets", "feedback", "jobs")
RUN_COLS = ("run_id", "customer_id", "vid", "appraiser", "status", "mode", "requested_by", "created_at", "updated_at",
            "headline", "verdict", "score", "revisions", "issues", "needs_audit", "report_hash", "ms", "log")
REPORT_COLS = ("report_id", "run_id", "customer_id", "vid", "published_at", "report", "signed_by", "audited_by")
DEAL_COLS = ("run_id", "customer_id", "vid", "status", "detail", "ts")


def _jsonb(value, default):
    if value is None:
        value = default
    elif isinstance(value, str):
        value = json.loads(value) if value else default
    return Jsonb(value)


def read_source(state_dir: str | Path) -> dict:
    """한 날짜 상태 폴더에서 SQLite 테이블과 commerce JSONL을 읽는다."""
    state = Path(state_dir)
    out = {"state_dir": str(state), "core": {t: [] for t in CORE_TABLES}, "commerce": {k: [] for k in sorted(KINDS)}}
    db = state / "app.sqlite"
    if db.exists():
        conn = sqlite3.connect(db)
        conn.row_factory = sqlite3.Row
        try:
            for table in CORE_TABLES:
                out["core"][table] = [dict(r) for r in conn.execute(f"SELECT * FROM {table}").fetchall()]
        finally:
            conn.close()
    for kind in sorted(KINDS):
        p = state / f"{kind}.jsonl"
        if p.exists():
            out["commerce"][kind] = [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]
    return out


def _insert_runs(conn, rows: list[dict]) -> int:
    if not rows:
        return 0
    cols = ", ".join(RUN_COLS)
    updates = ", ".join(f"{c}=EXCLUDED.{c}" for c in RUN_COLS if c != "run_id")
    sql = f"INSERT INTO runs({cols}) VALUES({', '.join(['%s'] * len(RUN_COLS))}) ON CONFLICT (run_id) DO UPDATE SET {updates}"
    n = 0
    for r in rows:
        vals = [r.get(c) for c in RUN_COLS]
        vals[RUN_COLS.index("log")] = _jsonb(vals[RUN_COLS.index("log")], [])
        n += conn.execute(sql, vals).rowcount
    return n


def _insert_reports(conn, rows: list[dict]) -> int:
    if not rows:
        return 0
    cols = ", ".join(REPORT_COLS)
    updates = ", ".join(f"{c}=EXCLUDED.{c}" for c in REPORT_COLS if c != "report_id")
    sql = f"INSERT INTO reports({cols}) VALUES({', '.join(['%s'] * len(REPORT_COLS))}) ON CONFLICT (report_id) DO UPDATE SET {updates}"
    n = 0
    for r in rows:
        vals = [r.get(c) for c in REPORT_COLS]
        vals[REPORT_COLS.index("report")] = _jsonb(vals[REPORT_COLS.index("report")], {})
        n += conn.execute(sql, vals).rowcount
    return n


def _insert_deals(conn, rows: list[dict]) -> int:
    if not rows:
        return 0
    cols = ", ".join(DEAL_COLS)
    updates = ", ".join(f"{c}=EXCLUDED.{c}" for c in DEAL_COLS if c != "run_id")
    sql = f"INSERT INTO deals({cols}) VALUES({', '.join(['%s'] * len(DEAL_COLS))}) ON CONFLICT (run_id) DO UPDATE SET {updates}"
    n = 0
    for r in rows:
        vals = [r.get(c) for c in DEAL_COLS]
        vals[DEAL_COLS.index("detail")] = _jsonb(vals[DEAL_COLS.index("detail")], {})
        n += conn.execute(sql, vals).rowcount
    return n


def _insert_sharing(conn, rows: list[dict], source_state: str) -> int:
    sql = ("INSERT INTO sharing(run_id, customer_id, partner, provider, purpose, fields, status, ts, source_state, source_id) "
           "VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (source_state, source_id) DO UPDATE SET "
           "run_id=EXCLUDED.run_id, customer_id=EXCLUDED.customer_id, partner=EXCLUDED.partner, provider=EXCLUDED.provider, "
           "purpose=EXCLUDED.purpose, fields=EXCLUDED.fields, status=EXCLUDED.status, ts=EXCLUDED.ts")
    n = 0
    for r in rows:
        n += conn.execute(sql, (r["run_id"], r["customer_id"], r["partner"], r["provider"], r["purpose"],
                                _jsonb(r.get("fields"), []), r["status"], r["ts"], source_state, r["id"])).rowcount
    return n


def _insert_tickets(conn, rows: list[dict], source_state: str) -> int:
    sql = ("INSERT INTO tickets(customer_id, topic, transcript, status, memo, handled_by, ts, source_state, source_id) "
           "VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (source_state, source_id) DO UPDATE SET "
           "customer_id=EXCLUDED.customer_id, topic=EXCLUDED.topic, transcript=EXCLUDED.transcript, status=EXCLUDED.status, "
           "memo=EXCLUDED.memo, handled_by=EXCLUDED.handled_by, ts=EXCLUDED.ts")
    n = 0
    for r in rows:
        n += conn.execute(sql, (r["customer_id"], r["topic"], _jsonb(r.get("transcript"), []), r["status"],
                                r.get("memo") or "", r.get("handled_by") or "", r["ts"], source_state, r["id"])).rowcount
    return n


def _insert_feedback(conn, rows: list[dict], source_state: str) -> int:
    sql = ('INSERT INTO feedback(run_id, customer_id, "user", kind, score, comment, ts, source_state, source_id) '
           "VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (source_state, source_id) DO UPDATE SET "
           'run_id=EXCLUDED.run_id, customer_id=EXCLUDED.customer_id, "user"=EXCLUDED."user", kind=EXCLUDED.kind, '
           "score=EXCLUDED.score, comment=EXCLUDED.comment, ts=EXCLUDED.ts")
    n = 0
    for r in rows:
        n += conn.execute(sql, (r["run_id"], r["customer_id"], r["user"], r["kind"], r["score"],
                                r.get("comment") or "", r["ts"], source_state, r["id"])).rowcount
    return n


def _insert_jobs(conn, rows: list[dict]) -> int:
    sql = ("INSERT INTO jobs(job_key, run_id, ts) VALUES(%s,%s,%s) ON CONFLICT (job_key) DO UPDATE SET "
           "run_id=EXCLUDED.run_id, ts=EXCLUDED.ts")
    return sum(conn.execute(sql, (r["job_key"], r["run_id"], r["ts"])).rowcount for r in rows)


def _insert_core(conn, core: dict, source_state: str) -> dict:
    return {"runs": _insert_runs(conn, core["runs"]), "reports": _insert_reports(conn, core["reports"]),
            "deals": _insert_deals(conn, core["deals"]),
            "sharing": _insert_sharing(conn, core["sharing"], source_state), "tickets": _insert_tickets(conn, core["tickets"], source_state),
            "feedback": _insert_feedback(conn, core["feedback"], source_state), "jobs": _insert_jobs(conn, core["jobs"])}


def _insert_commerce(conn, rows_by_kind: dict[str, list[dict]]) -> dict:
    cols = ("kind", "event_key", "record_id", "subject_id", "run_id", "customer_id", "vid", "amount", "recorded_at", "payload")
    sql = (f"INSERT INTO commerce_events({', '.join(cols)}) VALUES({', '.join(['%s'] * len(cols))}) "
           "ON CONFLICT (event_key) DO NOTHING")
    counts = {}
    for kind in sorted(KINDS):
        n = 0
        for rec in rows_by_kind.get(kind, []):
            part = event_parts(kind, rec)
            vals = tuple(part[c] if c != "payload" else Jsonb(part["payload"]) for c in cols)
            n += conn.execute(sql, vals).rowcount
        counts[kind] = n
    return counts


def _table_count(conn, table: str) -> int:
    return int(conn.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()["n"])


def _commerce_counts(conn) -> dict:
    rows = conn.execute("SELECT kind, COUNT(*) AS n FROM commerce_events GROUP BY kind").fetchall()
    return {r["kind"]: int(r["n"]) for r in rows}


def migrate_with_conn(conn, state_dir: str | Path) -> dict:
    src = read_source(state_dir)
    with conn.transaction():
        core = _insert_core(conn, src["core"], Path(state_dir).name)
        commerce = _insert_commerce(conn, src["commerce"])
    return {"state_dir": str(state_dir), "source_counts": {t: len(src["core"][t]) for t in CORE_TABLES} |
            {k: len(src["commerce"][k]) for k in sorted(KINDS)},
            "affected_core": core, "inserted_commerce": commerce,
            "postgres_counts": {t: _table_count(conn, t) for t in CORE_TABLES} | {"commerce_events": _table_count(conn, "commerce_events")},
            "commerce_counts": _commerce_counts(conn)}


def migrate(state_dir: str | Path, database_url: str | None = None) -> dict:
    conn = connect_postgres(database_url)
    try:
        return migrate_with_conn(conn, state_dir)
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="trippick SQLite/JSONL 원장 → PostgreSQL 이관")
    ap.add_argument("--state-dir", default="", help="이관할 data/state/v<버전>/<날짜> 폴더(기본: 현재 기준일 상태)")
    ap.add_argument("--all-state-dirs", action="store_true", help="data/state 아래 모든 날짜 폴더 이관")
    ap.add_argument("--database-url", default=settings.database_url, help="postgresql://... (기본: DATABASE_URL/TRIP_DATABASE_URL/NEON_DATABASE_URL)")
    args = ap.parse_args(argv)
    if not args.database_url:
        ap.error("DATABASE_URL 또는 --database-url 이 필요합니다")
    if args.all_state_dirs:
        base = ROOT / "data" / "state"
        dirs = [p for p in sorted(base.rglob("*")) if p.is_dir() and ((p / "app.sqlite").exists() or any(p.glob("*.jsonl")))]
    else:
        dirs = [Path(args.state_dir) if args.state_dir else settings.state_dir]
    conn = connect_postgres(args.database_url)
    try:
        result = {"backend": backend_info(args.database_url), "migrated": [migrate_with_conn(conn, p) for p in dirs]}
    finally:
        conn.close()
    print(json.dumps(result, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
