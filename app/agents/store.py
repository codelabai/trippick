"""실행 원장·검증서 보관함·예약·제3자 제공 내역·상담 티켓·피드백 저장소(SQLite). (Day014 저장소, Day060 내구성, Day085 피드백)

그래프 상태(중간 결과·대기 위치)는 LangGraph 체크포인터(checkpoints.sqlite)가, 사람이 보는 목록(검증 라인·검증서·예약)은
이 원장(app.sqlite)이 맡는다. 둘 다 파일이라 서버가 재시작돼도 서명 대기 검증이 그대로 남는다.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time

from ..config import settings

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
                "rejected": "반려", "failed": "실패"}


class Store:
    def __init__(self, path=None):
        self.path = path or settings.state_dir / "app.sqlite"
        self.conn = sqlite3.connect(self.path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.lock = threading.Lock()
        with self.lock:
            self.conn.executescript(SCHEMA)

    def _exec(self, q: str, args=()) -> None:
        with self.lock:
            self.conn.execute(q, args)
            self.conn.commit()

    def _all(self, q: str, args=()) -> list[sqlite3.Row]:
        with self.lock:
            return self.conn.execute(q, args).fetchall()

    # ------------------------------------------------------------------ 실행 원장
    def create(self, run_id: str, customer_id: str, vid: str, appraiser: str, mode: str, requested_by: str) -> None:
        now = time.time()
        self._exec("INSERT INTO runs(run_id, customer_id, vid, appraiser, status, mode, requested_by, created_at, updated_at) "
                   "VALUES(?,?,?,?,?,?,?,?,?)", (run_id, customer_id, vid, appraiser, "running", mode, requested_by, now, now))

    def update(self, run_id: str, **fields) -> None:
        if not fields:
            return
        if "log" in fields:
            fields["log"] = json.dumps(fields["log"], ensure_ascii=False)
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
        d["log"] = json.loads(d.get("log") or "[]")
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
        self._exec("INSERT OR REPLACE INTO reports VALUES(?,?,?,?,?,?,?,?)",
                   (report_id, run_id, customer_id, vid, published_at, json.dumps(report, ensure_ascii=False), signed_by, audited_by))

    def reports(self, customer_id: str | None = None) -> list[dict]:
        q, args = ("SELECT * FROM reports WHERE customer_id=? ORDER BY published_at DESC", (customer_id,)) if customer_id else \
            ("SELECT * FROM reports ORDER BY published_at DESC", ())
        return [dict(r) | {"report": json.loads(r["report"])} for r in self._all(q, args)]

    def report_for(self, run_id: str) -> dict | None:
        r = self._all("SELECT * FROM reports WHERE run_id=?", (run_id,))
        return dict(r[0]) | {"report": json.loads(r[0]["report"])} if r else None

    # ------------------------------------------------------------------ 예약
    def save_deal(self, run_id: str, customer_id: str, vid: str, status: str, detail: dict) -> None:
        self._exec("INSERT OR REPLACE INTO deals VALUES(?,?,?,?,?,?)",
                   (run_id, customer_id, vid, status, json.dumps(detail, ensure_ascii=False), time.time()))

    def deals(self, customer_id: str | None = None) -> list[dict]:
        q, args = ("SELECT * FROM deals WHERE customer_id=? ORDER BY ts DESC", (customer_id,)) if customer_id else \
            ("SELECT * FROM deals ORDER BY ts DESC", ())
        return [dict(r) | {"detail": json.loads(r["detail"])} for r in self._all(q, args)]

    # ------------------------------------------------------------------ 개인정보 제3자 제공 내역
    def add_sharing(self, run_id: str, customer_id: str, partner: str, provider: str, purpose: str, fields: list[str], status: str) -> None:
        self._exec("INSERT INTO sharing(run_id, customer_id, partner, provider, purpose, fields, status, ts) VALUES(?,?,?,?,?,?,?,?)",
                   (run_id, customer_id, partner, provider, purpose, json.dumps(fields, ensure_ascii=False), status, time.time()))

    def sharing(self, customer_id: str | None = None) -> list[dict]:
        q, args = ("SELECT * FROM sharing WHERE customer_id=? ORDER BY ts DESC", (customer_id,)) if customer_id else \
            ("SELECT * FROM sharing ORDER BY ts DESC", ())
        return [dict(r) | {"fields": json.loads(r["fields"])} for r in self._all(q, args)]

    # ------------------------------------------------------------------ 상담 연결 티켓
    def add_ticket(self, customer_id: str, topic: str, transcript: list[dict]) -> int:
        with self.lock:
            cur = self.conn.execute("INSERT INTO tickets(customer_id, topic, transcript, status, memo, handled_by, ts) VALUES(?,?,?,?,?,?,?)",
                                    (customer_id, topic, json.dumps(transcript, ensure_ascii=False), "open", "", "", time.time()))
            self.conn.commit()
            return cur.lastrowid

    def tickets(self, status: str | None = None) -> list[dict]:
        q, args = ("SELECT * FROM tickets WHERE status=? ORDER BY ts DESC", (status,)) if status else ("SELECT * FROM tickets ORDER BY ts DESC", ())
        return [dict(r) | {"transcript": json.loads(r["transcript"])} for r in self._all(q, args)]

    def close_ticket(self, tid: int, memo: str, by: str) -> None:
        self._exec("UPDATE tickets SET status='closed', memo=?, handled_by=? WHERE id=?", (memo[:300], by, tid))

    # ------------------------------------------------------------------ 피드백 (Day085)
    def add_feedback(self, run_id: str, customer_id: str, user: str, kind: str, score: float, comment: str = "") -> None:
        self._exec("INSERT INTO feedback(run_id, customer_id, user, kind, score, comment, ts) VALUES(?,?,?,?,?,?,?)",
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

    def mark_job(self, key: str, run_id: str) -> None:
        self._exec("INSERT OR REPLACE INTO jobs VALUES(?,?,?)", (key, run_id, time.time()))
