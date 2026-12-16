"""실행 원장·검증서 보관함·예약·제3자 제공 내역·상담 티켓·피드백 저장소. (Day014 저장소, Day060 내구성, Day085 피드백)

기본은 SQLite 파일(app.sqlite)이다. `DATABASE_URL`(또는 `TRIP_DATABASE_URL`)이 있으면 같은 인터페이스로 PostgreSQL(Neon 등)에 저장한다.
그래프 상태(중간 결과·대기 위치)는 LangGraph 체크포인터가, 사람이 보는 목록(검증 라인·검증서·예약)은 이 원장이 맡는다.
둘 다 서버가 재시작돼도 서명 대기 검증이 그대로 남는다.
"""
from __future__ import annotations

import json
import logging
import sqlite3
import threading
import time

from ..config import settings
from ..db import connect_postgres, pg_retry

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
  run_id TEXT PRIMARY KEY, customer_id TEXT, vid TEXT, appraiser TEXT, status TEXT, mode TEXT, requested_by TEXT,
  created_at REAL, updated_at REAL, headline TEXT, verdict TEXT, score INTEGER, revisions INTEGER DEFAULT 0, issues INTEGER DEFAULT 0,
  needs_audit INTEGER DEFAULT 0, report_hash TEXT, ms REAL DEFAULT 0, log TEXT DEFAULT '[]'
);
CREATE TABLE IF NOT EXISTS reports (
  report_id TEXT PRIMARY KEY, run_id TEXT, customer_id TEXT, vid TEXT, published_at TEXT, report TEXT, signed_by TEXT, audited_by TEXT
);
CREATE TABLE IF NOT EXISTS deals (
  run_id TEXT PRIMARY KEY, customer_id TEXT, vid TEXT, status TEXT, detail TEXT, ts REAL
);
CREATE TABLE IF NOT EXISTS sharing (
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT, customer_id TEXT, partner TEXT, provider TEXT, purpose TEXT, fields TEXT,
  status TEXT, ts REAL
);
CREATE TABLE IF NOT EXISTS tickets (
  id INTEGER PRIMARY KEY AUTOINCREMENT, customer_id TEXT, topic TEXT, transcript TEXT, status TEXT, memo TEXT, handled_by TEXT, ts REAL
);
CREATE TABLE IF NOT EXISTS feedback (
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT, customer_id TEXT, user TEXT, kind TEXT, score REAL, comment TEXT, ts REAL
);
CREATE TABLE IF NOT EXISTS jobs (
  job_key TEXT PRIMARY KEY, run_id TEXT, ts REAL
);
"""
STATUS_LABEL = {"running": "진단 중", "pending_appraiser": "컨설턴트 서명 대기", "pending_audit": "품질감사 대기",
                "published": "검증서 발행", "reserved": "예약 완료", "reserve_failed": "예약 실패 · 환불", "declined": "고객 보류",
                "rejected": "반려", "failed": "실패", "archived": "보관 · 시연 초기화"}


def _json_value(value, default):
    if value is None:
        return default
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return default
    return value


class Store:
    """검증 실행·발행 검증서 원장. SQLite와 Postgres를 같은 메서드로 감싼 작은 어댑터다."""

    def __init__(self, path=None, database_url: str | None = None):
        self.database_url = settings.database_url if database_url is None else database_url
        self.pg = bool(self.database_url)
        self.backend = "postgres" if self.pg else "sqlite"
        self.lock = threading.RLock()
        if self.pg:
            self.path = None
            self.conn = connect_postgres(self.database_url)
        else:
            self.path = path or settings.state_dir / "app.sqlite"
            self.conn = sqlite3.connect(self.path, check_same_thread=False)
            self.conn.row_factory = sqlite3.Row
            with self.lock:
                self.conn.executescript(SCHEMA)

    def _q(self, q: str) -> str:
        return q.replace("?", "%s") if self.pg else q

    def _json_param(self, value):
        if self.pg:
            from psycopg.types.json import Jsonb
            return Jsonb(value)
        return json.dumps(value, ensure_ascii=False)

    def _retry(self, fn):
        return pg_retry(self, self.database_url, fn) if self.pg else fn()

    def _rollback(self) -> None:
        if not (self.pg and self.conn.closed):
            self.conn.rollback()

    def _exec(self, q: str, args=()) -> None:
        def go():
            try:
                self.conn.execute(self._q(q), args)
                self.conn.commit()
            except Exception:
                self._rollback()
                raise
        with self.lock:
            self._retry(go)

    def _all(self, q: str, args=()) -> list:
        def go():
            rows = self.conn.execute(self._q(q), args).fetchall()
            if self.pg:
                self.conn.commit()          # 읽기 트랜잭션을 오래 붙들지 않는다
            return rows
        with self.lock:
            return self._retry(go)

    # ------------------------------------------------------------------ 실행 원장
    def create(self, run_id: str, customer_id: str, vid: str, appraiser: str, mode: str, requested_by: str) -> None:
        now = time.time()
        self._exec("INSERT INTO runs(run_id, customer_id, vid, appraiser, status, mode, requested_by, created_at, updated_at) "
                   "VALUES(?,?,?,?,?,?,?,?,?)", (run_id, customer_id, vid, appraiser, "running", mode, requested_by, now, now))

    def update(self, run_id: str, **fields) -> None:
        if not fields:
            return
        fields = dict(fields)
        if "log" in fields:
            fields["log"] = self._json_param(fields["log"])
        fields["updated_at"] = time.time()
        cols = ", ".join(f"{k}=?" for k in fields)
        self._exec(f"UPDATE runs SET {cols} WHERE run_id=?", (*fields.values(), run_id))

    def append_log(self, run_id: str, entry: dict) -> None:
        row = self.get(run_id)
        if row:
            self.update(run_id, log=row["log"] + [entry | {"ts": time.strftime("%H:%M:%S")}])

    def get(self, run_id: str) -> dict | None:
        r = self._all("SELECT * FROM runs WHERE run_id=?", (run_id,))
        return self._row(r[0]) if r else None

    @staticmethod
    def _row(r) -> dict:
        d = dict(r)
        d["log"] = _json_value(d.get("log"), [])
        d["status_label"] = STATUS_LABEL.get(d["status"], d["status"])
        return d

    def list(self, customer_id: str | None = None, appraiser: str | None = None, status: str | None = None, limit: int = 300) -> list[dict]:
        q, args = "SELECT * FROM runs WHERE 1=1", []
        for col, val in (("customer_id", customer_id), ("appraiser", appraiser), ("status", status)):
            if val is not None:
                q += f" AND {col}=?"
                args.append(val)
        q += " ORDER BY created_at DESC LIMIT ?"
        args.append(limit)
        return [self._row(r) for r in self._all(q, args)]

    # ------------------------------------------------------------------ 검증서 보관함(고객이 받는 것)
    def save_report(self, report_id: str, run_id: str, customer_id: str, vid: str, published_at: str, report: dict, signed_by: str,
                    audited_by: str = "") -> None:
        payload = self._json_param(report)
        if self.pg:
            sql = ("INSERT INTO reports(report_id, run_id, customer_id, vid, published_at, report, signed_by, audited_by) "
                   "VALUES(?,?,?,?,?,?,?,?) ON CONFLICT (report_id) DO UPDATE SET "
                   "run_id=EXCLUDED.run_id, customer_id=EXCLUDED.customer_id, vid=EXCLUDED.vid, published_at=EXCLUDED.published_at, "
                   "report=EXCLUDED.report, signed_by=EXCLUDED.signed_by, audited_by=EXCLUDED.audited_by")
        else:
            sql = "INSERT OR REPLACE INTO reports VALUES(?,?,?,?,?,?,?,?)"
        self._exec(sql, (report_id, run_id, customer_id, vid, published_at, payload, signed_by, audited_by))

    def reports(self, customer_id: str | None = None) -> list[dict]:
        q, args = ("SELECT * FROM reports WHERE customer_id=? ORDER BY published_at DESC", (customer_id,)) if customer_id else \
            ("SELECT * FROM reports ORDER BY published_at DESC", ())
        return [dict(r) | {"report": _json_value(r["report"], {})} for r in self._all(q, args)]

    def report_for(self, run_id: str) -> dict | None:
        r = self._all("SELECT * FROM reports WHERE run_id=?", (run_id,))
        return dict(r[0]) | {"report": _json_value(r[0]["report"], {})} if r else None

    # ------------------------------------------------------------------ 예약
    def save_deal(self, run_id: str, customer_id: str, vid: str, status: str, detail: dict) -> None:
        payload = self._json_param(detail)
        if self.pg:
            sql = ("INSERT INTO deals(run_id, customer_id, vid, status, detail, ts) VALUES(?,?,?,?,?,?) "
                   "ON CONFLICT (run_id) DO UPDATE SET customer_id=EXCLUDED.customer_id, vid=EXCLUDED.vid, "
                   "status=EXCLUDED.status, detail=EXCLUDED.detail, ts=EXCLUDED.ts")
        else:
            sql = "INSERT OR REPLACE INTO deals VALUES(?,?,?,?,?,?)"
        self._exec(sql, (run_id, customer_id, vid, status, payload, time.time()))

    def deals(self, customer_id: str | None = None) -> list[dict]:
        q, args = ("SELECT * FROM deals WHERE customer_id=? ORDER BY ts DESC", (customer_id,)) if customer_id else \
            ("SELECT * FROM deals ORDER BY ts DESC", ())
        return [dict(r) | {"detail": _json_value(r["detail"], {})} for r in self._all(q, args)]

    # ------------------------------------------------------------------ 개인정보 제3자 제공 내역
    def add_sharing(self, run_id: str, customer_id: str, partner: str, provider: str, purpose: str, fields: list[str], status: str) -> None:
        self._exec("INSERT INTO sharing(run_id, customer_id, partner, provider, purpose, fields, status, ts) VALUES(?,?,?,?,?,?,?,?)",
                   (run_id, customer_id, partner, provider, purpose, self._json_param(fields), status, time.time()))

    def sharing(self, customer_id: str | None = None) -> list[dict]:
        q, args = ("SELECT * FROM sharing WHERE customer_id=? ORDER BY ts DESC", (customer_id,)) if customer_id else \
            ("SELECT * FROM sharing ORDER BY ts DESC", ())
        return [dict(r) | {"fields": _json_value(r["fields"], [])} for r in self._all(q, args)]

    # ------------------------------------------------------------------ 상담 연결 티켓
    def add_ticket(self, customer_id: str, topic: str, transcript: list[dict]) -> int:
        payload = self._json_param(transcript)
        if self.pg:
            def go():
                try:
                    row = self.conn.execute(
                        "INSERT INTO tickets(customer_id, topic, transcript, status, memo, handled_by, ts) "
                        "VALUES(%s,%s,%s,%s,%s,%s,%s) RETURNING id",
                        (customer_id, topic, payload, "open", "", "", time.time())).fetchone()
                    self.conn.commit()
                    return int(row["id"])
                except Exception:
                    self._rollback()
                    raise
            with self.lock:
                return self._retry(go)
        with self.lock:
            cur = self.conn.execute("INSERT INTO tickets(customer_id, topic, transcript, status, memo, handled_by, ts) VALUES(?,?,?,?,?,?,?)",
                                    (customer_id, topic, payload, "open", "", "", time.time()))
            self.conn.commit()
            return cur.lastrowid

    def tickets(self, status: str | None = None) -> list[dict]:
        q, args = ("SELECT * FROM tickets WHERE status=? ORDER BY ts DESC", (status,)) if status else ("SELECT * FROM tickets ORDER BY ts DESC", ())
        return [dict(r) | {"transcript": _json_value(r["transcript"], [])} for r in self._all(q, args)]

    def close_ticket(self, tid: int, memo: str, by: str) -> None:
        self._exec("UPDATE tickets SET status='closed', memo=?, handled_by=? WHERE id=?", (memo[:300], by, tid))

    # ------------------------------------------------------------------ 피드백 (Day085)
    def add_feedback(self, run_id: str, customer_id: str, user: str, kind: str, score: float, comment: str = "") -> None:
        user_col = '"user"' if self.pg else "user"
        self._exec(f"INSERT INTO feedback(run_id, customer_id, {user_col}, kind, score, comment, ts) VALUES(?,?,?,?,?,?,?)",
                   (run_id, customer_id, user, kind, score, comment[:300], time.time()))

    def feedback(self) -> list[dict]:
        return [dict(r) for r in self._all("SELECT * FROM feedback ORDER BY ts DESC")]

    def feedback_summary(self) -> dict:
        rows = self.feedback()
        thumbs = [r for r in rows if r["kind"] == "thumbs"]
        return {"count": len(thumbs), "positive": round(sum(r["score"] for r in thumbs) / len(thumbs), 3) if thumbs else None,
                "rejects": sum(1 for r in rows if r["kind"] == "reject"), "comments": [r for r in rows if r["comment"]][:10]}

    # ------------------------------------------------------------------ 작업 큐 멱등성
    def job_done(self, key: str) -> str | None:
        r = self._all("SELECT run_id FROM jobs WHERE job_key=?", (key,))
        return r[0]["run_id"] if r else None

    def clear_jobs(self) -> int:
        """밤사이 요청 처리 기록을 비운다(시연 초기화) — 다시 처리할 수 있게. 지운 행 수를 돌려준다."""
        n = len(self._all("SELECT job_key FROM jobs"))
        self._exec("DELETE FROM jobs")
        return n

    def mark_job(self, key: str, run_id: str) -> None:
        if self.pg:
            self._exec("INSERT INTO jobs(job_key, run_id, ts) VALUES(?,?,?) ON CONFLICT (job_key) DO UPDATE SET "
                       "run_id=EXCLUDED.run_id, ts=EXCLUDED.ts", (key, run_id, time.time()))
        else:
            self._exec("INSERT OR REPLACE INTO jobs VALUES(?,?,?)", (key, run_id, time.time()))


def make_store(database_url: str | None = None, path=None) -> Store:
    """DATABASE_URL/TRIP_DATABASE_URL이 있으면 PostgreSQL을 시도하고, 없거나 첫 연결·스키마 준비가 실패하면 SQLite로 대체한다.

    원장이 중간에 조용히 바뀌는 일은 없다 — 한번 Postgres로 뜬 프로세스의 쓰기 오류는 그대로 실패한다.
    대체는 '기동 시 연결 불가'에만 적용하고 `/health`·운영 콘솔에 현재 backend를 표시한다.
    """
    url = settings.database_url if database_url is None else database_url
    if url:
        try:
            st = Store(path=path, database_url=url)
            logging.getLogger(__name__).info("실행 원장: PostgreSQL")
            return st
        except Exception as e:
            logging.getLogger(__name__).warning("PostgreSQL 연결 실패 — SQLite 파일 원장으로 대체합니다: %s", type(e).__name__)
    return Store(path=path, database_url="")
