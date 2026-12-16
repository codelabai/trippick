"""TRIPPICK 여행 계획 검증 플랫폼 리소스 API. (Day006~016 백엔드·인증, Day107 클라이언트 연동, Day111 운영)

실행: uvicorn app.main:app --port 8050   (인가 서버 :8051, 제휴사 A2A: 여유캐피탈 :8052 · 안심여행보험 :8053)

scope 와 화면
  (공개)                         패키지 목록·상세 — 로그인 없이 둘러보기
  report:read                    내 검증서(고객) / 검증 라인 조회(임직원)
  verdict:request · chat:ask     검증 받기(제휴 견적 동의 포함) · 문의 챗
  deal:approve                   예약(예약금 결제) — 고객 본인
  verdict:review · verdict:sign  검증 라인(서명 대기 · 검토 · 서명 · 수정 · 반려) — 담당 지점 여행 검증 컨설턴트
  audit:approve                  품질감사 2차 확인
  consult:read · consult:write   상담 연결 큐 — 고객상담
  run:create · ops:read          운영: 검증 실행·작업 큐 / 운영 콘솔
  ops:admin · audit:read         장애 주입·전환 / 감사 로그 — 로그인 때 받지 않는 권한(step-up)
"""
from __future__ import annotations

import asyncio
import json
import logging
import queue
import threading
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from .config import ROOT, settings
from .domain import CLASS_LABEL, CLASS_RANK, ROLE_LABEL, Principal, appraiser_of, can_view_run, customers, listings, models
from .security.clients import client_for
from .security.ratelimit import TokenBucket
from .security.tokens import TokenError, verify

log = logging.getLogger("trippick")
logging.basicConfig(level=logging.INFO, format="%(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
bucket = TokenBucket(settings.bucket_capacity, settings.bucket_refill_per_sec)


class State:
    ready = False
    boot_ms = 0.0
    last_jobs: str = ""
    jobs_result: list = []


state = State()


def run_jobs_as_service() -> list:
    """밤사이 접수된 검증 요청을 검증 작업자(서비스 토큰, client_credentials)로 처리한다."""
    from .agents import runner
    from .security.tokens import service_token
    tok = service_token()
    p, _ = verify(tok)
    state.last_jobs = settings.today.isoformat()
    state.jobs_result = runner.process_requests(p, tok)
    log.info(json.dumps({"event": "request_jobs", "runs": len(state.jobs_result)}))
    return state.jobs_result


async def worker_loop():
    while True:
        try:
            if state.last_jobs != settings.today.isoformat():
                await asyncio.to_thread(run_jobs_as_service)
        except Exception as e:  # 실패는 다음 주기에 다시 시도한다
            log.info(json.dumps({"event": "jobs_error", "error": str(e)[:200]}))
        await asyncio.sleep(60)


@asynccontextmanager
async def lifespan(app: FastAPI):
    t = time.perf_counter()
    from .gateway.gateway import gateway
    from .lake.runtime import lake
    await asyncio.to_thread(lake)
    await asyncio.to_thread(gateway)
    state.ready, state.boot_ms = True, round((time.perf_counter() - t) * 1000)
    log.info(json.dumps({"event": "ready", "ms": state.boot_ms}))
    task = asyncio.create_task(worker_loop()) if settings.worker_on else None
    yield
    if task:
        task.cancel()


app = FastAPI(title="TRIPPICK 여행 계획 검증 API", version="1.0.0", lifespan=lifespan,
              description="트립픽트래블 여행 계획 검증 멀티에이전트 플랫폼 API (교육용 가상 데이터)")


@app.middleware("http")
async def access_log(request: Request, call_next):
    rid = request.headers.get("x-request-id", uuid.uuid4().hex[:12])
    t = time.perf_counter()
    response = await call_next(request)
    response.headers["x-request-id"] = rid
    log.info(json.dumps({"event": "http", "rid": rid, "method": request.method, "path": request.url.path,
                         "status": response.status_code, "ms": round((time.perf_counter() - t) * 1000, 1)}))
    return response


# ---------------------------------------------------------------- 인가
PRM_PATH = "/.well-known/oauth-protected-resource"
SCOPES = ["report:read", "verdict:request", "chat:ask", "deal:approve", "verdict:review", "verdict:sign", "audit:approve", "consult:read",
          "consult:write", "run:create", "ops:read", "lake:read", "ops:admin", "audit:read"]
bearer = HTTPBearer(auto_error=False)


def oauth_challenge(e: TokenError, prm_url: str) -> HTTPException:
    parts = [f'resource_metadata="{prm_url}"', f'error="{e.error}"']
    if e.status == 403 and e.scope:
        parts.append(f'scope="{e.scope}"')
    return HTTPException(e.status, {"error": e.error, "error_description": e.desc, "scope": e.scope or None},
                         headers={"WWW-Authenticate": "Bearer " + ", ".join(parts)})


class Caller:
    def __init__(self, p: Principal, token: str):
        self.p, self.token = p, token


def require(*scopes: str):
    def dep(request: Request, cred: HTTPAuthorizationCredentials | None = Depends(bearer)) -> Caller:
        prm_url = str(request.base_url).rstrip("/") + PRM_PATH
        if cred is None:
            raise oauth_challenge(TokenError("invalid_token", "Bearer 토큰이 필요합니다"), prm_url)
        try:
            p, claims = verify(cred.credentials, set(scopes))
            if p.role != "service" and claims.get("client_id") != client_for(p.role):   # 고객 앱 토큰으로 임직원 API 를 못 쓴다(그 반대도)
                raise TokenError("invalid_token", "이 로그인 창용으로 발급된 토큰이 아닙니다(client 불일치)")
        except TokenError as e:
            raise oauth_challenge(e, prm_url) from e
        if not bucket.allow(p.username):
            wait = max(1, round(bucket.retry_after(p.username)))
            raise HTTPException(429, "요청이 너무 많습니다. 잠시 후 다시 시도하세요", headers={"Retry-After": str(wait)})
        return Caller(p, cred.credentials)
    return dep


def _run_error(e) -> HTTPException:
    return HTTPException(e.status, e.desc)


def _customer(c: Caller) -> str:
    if c.p.role != "customer":
        raise HTTPException(403, "고객 전용")
    return c.p.customer_id


# ---------------------------------------------------------------- 공개
def _persistence() -> dict:
    """실제로 선택된 저장소 백엔드(설정값이 아니라 기동 연결 결과)를 보여 준다. 비밀번호는 넣지 않는다."""
    from .agents.runner import GRAPH, STORE
    from .cache import cache_backend
    from .db import backend_info
    from .mcp.commerce_store import commerce_store
    graph_backend = {"backend": "memory", "configured": False}
    try:
        from .lake.runtime import lake
        graph_backend = getattr(lake().graph, "graph_backend", graph_backend)
    except Exception as e:
        graph_backend |= {"degraded": True, "error": type(e).__name__}
    pg = backend_info()
    pg.pop("backend", None)        # backend_info()는 설정 기준이라 실제 선택 결과는 아래 개별 값이 맡는다
    pg |= {"configured": bool(settings.database_url), "ledger": STORE.backend, "checkpoint": type(GRAPH.checkpointer).__name__,
           "commerce": commerce_store().backend}
    return {"postgres": pg, "cache": cache_backend().info(), "graph": graph_backend}


@app.get("/health")
def health():
    from .agents.llm import LLM
    try:
        from .buildsig import code_hash
        build = code_hash()
    except Exception:
        build = ""
    return {"status": "ok" if state.ready else "starting", "build": build, "model": LLM.name, "today": settings.today.isoformat(),
            "boot_ms": state.boot_ms, "worker": "on" if settings.worker_on else "off", "persistence": _persistence()}


@app.get(PRM_PATH)
def prm():
    return {"resource": settings.resource_uri, "authorization_servers": [settings.as_url], "scopes_supported": SCOPES,
            "bearer_methods_supported": ["header"], "resource_name": "TRIPPICK 여행 계획 검증 API"}


@app.get("/public/overview")
def public_overview():
    """로그인 화면용 공개 지표: 서비스 규모와 품질 게이트 결과(내용 없음)."""
    rep = _report()
    return {"today": settings.today.isoformat(), "listings": len(listings()), "inspected": sum(v["inspection"] for v in listings().values()),
            "gate": rep.get("release", {}).get("release"), "golden": rep.get("golden", {}).get("pass_rate"), "agents": 8, "mcp_servers": 7,
            "partners": 2}


def _listing_card(v: dict) -> dict:
    from .mcp.servers import current_price
    return {k: v[k] for k in ("vid", "model", "maker", "segment", "year", "km", "fuel", "accident", "branch", "color", "seller", "seats",
                              "certified", "listed_at", "inspection", "first_reg", "options", "replaced", "repaired")} | {"price": current_price(v["vid"])}


class SignupIn(BaseModel):
    username: str = Field(pattern=r"^[a-z][a-z0-9_]{2,19}$")
    password: str = Field(min_length=4, max_length=64)
    name: str = Field(min_length=2, max_length=20)
    age_band: str = Field(default="20대")
    budget: int = Field(default=100, ge=30, le=2000)
    travel_days: int = Field(default=3, ge=2, le=14)
    travelers: int = Field(default=2, ge=1, le=8)
    purpose: str = Field(default="", max_length=60)


_SIGNUP_LOCK = threading.Lock()
AGE_NUM = {"20대": 25, "30대": 35, "40대": 45, "50대": 55, "60대 이상": 65}


@app.post("/public/signup")
def public_signup(body: SignupIn):
    """회원가입 — 가상 플랫폼의 고객 계정과 여행자 프로필을 만든다.

    계정 원장은 인가 서버만 가지는 것이 원칙이지만, 이 시연은 두 프로세스가 같은 기준일 state 폴더를
    공유하므로 jsonl 원장 파일로 계정을 넘긴다(인가 서버는 authenticate 때마다 읽는다).
    """
    from .security.aserver import USERS, new_credential, signup_users
    with _SIGNUP_LOCK:
        taken = set(USERS) | set(signup_users())
        if body.username in taken:
            raise HTTPException(409, "이미 사용 중인 아이디입니다")
        seq = [int(u["customer_id"][1:]) for u in signup_users().values() if u.get("customer_id", "").startswith("C2")]
        cid = f"C{max(seq, default=200) + 1}"
        user_rec = {"username": body.username, "name": body.name, "customer_id": cid, **new_credential(body.password)}
        profile = {"name": body.name, "username": body.username, "age": AGE_NUM.get(body.age_band, 30), "age_band": body.age_band,
                   "travel_years": 0, "travel_band": "3년 미만", "credit_band": "4~6등급",
                   "budget": body.budget, "travel_days": body.travel_days, "travelers": body.travelers,
                   "passport_ready": True, "region": "", "channel": "앱 푸시", "phone": "", "email": "",
                   "down_payment": 10, "term": 12, "pace": "표준", "purpose": body.purpose or "자유 여행", "wishlist": []}
        with (settings.state_dir / "signup_users.jsonl").open("a", encoding="utf-8") as f:
            print(json.dumps(user_rec, ensure_ascii=False), file=f)
        with (settings.state_dir / "signup_customers.jsonl").open("a", encoding="utf-8") as f:
            print(json.dumps({"customer_id": cid, "profile": profile}, ensure_ascii=False), file=f)
    return {"ok": True, "username": body.username, "customer_id": cid}


@app.get("/listings")
def listing_list(segment: str = "", fuel: str = "", max_price: int = 0):
    """판매 중 패키지(공개). 공급사 설명은 목록에 싣지 않는다(상세에서 '공급사 주장'으로)."""
    rows = [_listing_card(v) for v in listings().values() if (not segment or segment == v["segment"]) and (not fuel or fuel == v["fuel"])]
    return {"items": [r for r in rows if not max_price or r["price"] <= max_price], "models": models()}


@app.get("/listings/{vid}")
def listing_detail(vid: str):
    from .mcp.servers import get_inspection, get_recalls
    v = listings().get(vid)
    if not v:
        raise HTTPException(404, "없는 패키지")
    ins = get_inspection(vid)
    return _listing_card(v) | {"description": v["description"], "model_info": models()[v["model"]],
                               "inspection_summary": {k: ins.get(k) for k in ("exists", "inspected_at", "age_days", "expired", "review_pages")},
                               "recalls": get_recalls(vid)["items"]}


# ---------------------------------------------------------------- 공통
@app.get("/me")
def me(c: Caller = Depends(require("report:read"))):
    from .security.aserver import USERS
    p = c.p
    u = USERS.get(p.username, {})
    out = {"username": p.username, "name": p.name, "role": p.role, "role_label": ROLE_LABEL.get(p.role, p.role), "title": u.get("title", ""),
           "scope": sorted(p.scope), "max_class": p.max_class, "class_label": CLASS_LABEL[p.max_class], "today": settings.today.isoformat()}
    if p.role == "customer":
        cu = customers()[p.customer_id]
        out |= {"customer_id": p.customer_id} | {k: cu[k] for k in ("age_band", "travel_band", "credit_band", "budget", "travel_days", "travelers",
                                                                  "passport_ready", "pace", "region", "channel", "purpose", "wishlist", "down_payment", "term")}
    if p.role == "appraiser":
        from .domain import data
        out["branches"] = sorted(b for b, a in data()["manifest"]["branches"].items() if a == p.username)
    return out


# ---------------------------------------------------------------- 고객
@app.get("/my/runs")
def my_runs(c: Caller = Depends(require("report:read"))):
    from .agents import runner
    rows = runner.STORE.list(customer_id=_customer(c))
    return {"runs": [r | {"open": runner.is_open_run(r)} for r in rows if r["status"] != "archived"]}


@app.get("/my/reports")
def my_reports(c: Caller = Depends(require("report:read"))):
    from .agents.runner import STORE, pending
    out = []
    for r in STORE.reports(_customer(c)):
        run = STORE.get(r["run_id"]) or {}
        out.append(r | {"status": run.get("status"), "status_label": run.get("status_label"), "awaiting": bool(pending(r["run_id"])),
                        "signed_name": _user_name(r.get("signed_by", "")), "audited_name": _user_name(r["audited_by"]) if r.get("audited_by") else ""})
    return {"reports": out, "deals": STORE.deals(c.p.customer_id)}


@app.get("/my/sharing")
def my_sharing(c: Caller = Depends(require("report:read"))):
    """개인정보 제3자 제공 내역: 언제 어느 제휴사에 어떤 항목이 나갔는지(값은 남기지 않는다)."""
    from .agents.runner import STORE
    return {"items": STORE.sharing(_customer(c))}


class VerdictIn(BaseModel):
    vid: str = Field(pattern=r"^TP-\d{4}$")
    consents: list[str] = Field(default_factory=list)


@app.post("/verdicts")
def request_verdict(body: VerdictIn, c: Caller = Depends(require("verdict:request"))):
    from .agents import runner
    cid = _customer(c)
    try:
        return runner.start(cid, body.vid, c.p, c.token, body.consents)
    except runner.RunError as e:
        raise _run_error(e) from e


@app.post("/verdicts/stream")
def request_verdict_stream(body: VerdictIn, c: Caller = Depends(require("verdict:request"))):
    """SSE: 에이전트 노드가 끝날 때마다 진행 이벤트, 마지막에 결과 요약. (Day008)"""
    from .agents import runner
    cid = _customer(c)
    q: queue.Queue = queue.Queue()

    def work():
        try:
            v = runner.start(cid, body.vid, c.p, c.token, body.consents, progress=lambda n: q.put({"event": "node", "node": n}))
            q.put({"event": "done", "run_id": v["run_id"], "status": v["status"], "verdict": v["verdict"].get("label")})
        except Exception as e:
            q.put({"event": "error", "error": getattr(e, "desc", str(e))[:200]})
        q.put(None)

    threading.Thread(target=work, daemon=True).start()

    def events():
        while (item := q.get()) is not None:
            yield f"data: {json.dumps(item, ensure_ascii=False)}\n\n"
    return StreamingResponse(events(), media_type="text/event-stream")


class DealIn(BaseModel):
    action: str = Field(pattern="^(reserve|decline)$")


@app.post("/runs/{run_id}/deal")
def deal(run_id: str, body: DealIn, c: Caller = Depends(require("deal:approve"))):
    from .agents import runner
    _visible_run(run_id, c.p)
    try:
        return runner.resume(run_id, {"action": body.action}, c.p, c.token)
    except runner.RunError as e:
        raise _run_error(e) from e


class AskIn(BaseModel):
    question: str = Field(min_length=2, max_length=300)


@app.post("/chat")
def chat(body: AskIn, c: Caller = Depends(require("chat:ask"))):
    from .agents.runner import STORE
    from .chat.service import ask
    return ask(body.question, c.p, STORE.reports(c.p.customer_id) if c.p.role == "customer" else [])


class FeedbackIn(BaseModel):
    run_id: str
    score: float = Field(ge=0, le=1)
    comment: str = Field("", max_length=300)


@app.post("/feedback")
def feedback(body: FeedbackIn, c: Caller = Depends(require("report:read"))):
    from .agents.runner import STORE
    if c.p.role != "customer" or not any(r["run_id"] == body.run_id for r in STORE.reports(c.p.customer_id)):
        raise HTTPException(404, "내 검증서가 아닙니다")
    STORE.add_feedback(body.run_id, c.p.customer_id, c.p.username, "thumbs", body.score, body.comment)
    return {"ok": True}


# ---------------------------------------------------------------- 임직원: 검차 라인
def _visible_run(run_id: str, p: Principal) -> dict:
    from .agents.runner import STORE
    row = STORE.get(run_id)
    if not row or not can_view_run(p, row):
        raise HTTPException(404, "없는 실행")       # 남의 지점·남의 고객 실행은 '없음'과 같은 응답
    return row


def _names(rows: list[dict]) -> list[dict]:
    names = {cid: cu["name"] for cid, cu in customers().items()}
    return [r | {"customer": names.get(r["customer_id"], ""), "model": listings()[r["vid"]]["model"], "branch": listings()[r["vid"]]["branch"]}
            for r in rows]


@app.get("/runs")
def runs(status: str = "", c: Caller = Depends(require("report:read"))):
    from .agents import runner
    if c.p.role == "customer":
        raise HTTPException(403, "임직원 전용")
    return {"runs": _names(runner.visible_runs(c.p, status or None))}


@app.get("/runs/{run_id}")
def run_view(run_id: str, c: Caller = Depends(require("report:read"))):
    from .agents import runner
    _visible_run(run_id, c.p)
    v = runner.view(run_id)
    return v | {"customer": customers()[v["customer_id"]]["name"], "appraiser_name": _user_name(v["appraiser"])}


def _user_name(u: str) -> str:
    from .security.aserver import USERS
    return USERS.get(u, {}).get("name", u)


@app.get("/runs/{run_id}/trace")
def run_trace(run_id: str, c: Caller = Depends(require("report:read"))):
    from .ops import tracing
    _visible_run(run_id, c.p)
    return {"run_id": run_id, "tree": tracing.tree(run_id)}


class DecisionIn(BaseModel):
    action: str = Field(pattern="^(approve|edit|revise|reject)$")
    comment: str = Field("", max_length=300)
    edits: dict | None = None


@app.post("/runs/{run_id}/decision")
def decide(run_id: str, body: DecisionIn, c: Caller = Depends(require("verdict:review"))):
    from .agents import runner
    _visible_run(run_id, c.p)
    try:
        return runner.resume(run_id, body.model_dump(exclude_none=True), c.p, c.token)
    except runner.RunError as e:
        raise _run_error(e) from e


class RunIn(BaseModel):
    customer_id: str
    vid: str


@app.post("/runs")
def create_run(body: RunIn, c: Caller = Depends(require("run:create"))):
    """운영 점검용 검증 실행(제휴 견적 동의는 실을 수 없다 — 고객 본인·작업자만)."""
    from .agents import runner
    try:
        return runner.start(body.customer_id, body.vid, c.p, c.token)
    except runner.RunError as e:
        raise _run_error(e) from e


@app.post("/jobs/requests")
def jobs(c: Caller = Depends(require("run:create"))):
    """밤사이 검증 요청을 지금 처리 — 검증 작업자(서비스 토큰)로 돌려 고객이 동의한 제휴 견적까지 붙는다."""
    return {"results": run_jobs_as_service()}


@app.post("/ops/demo/reset")
def ops_demo_reset(c: Caller = Depends(require("ops:admin"))):
    """데모 상태 초기화(시연용) — 실행을 지우지 않고 보관 처리하고, 열린 예약금은 환불·잡아 둔 좌석은 해제,
    장애 주입을 해제한 뒤 밤사이 요청을 다시 처리한다. 원장 기록은 지우지 않는다."""
    from .a2a.client import BREAKERS
    from .a2a.partners import ADMIN_KEY, APPS
    from .agents import runner
    archived = runner.archive_all(c.p.username)
    for b in BREAKERS.values():
        b.reset()
    for pid in APPS:
        try:
            http, base = _partner_http(pid)
            http.post(f"{base}/admin/faults", json={"mode": "none"}, headers={"X-Admin-Key": ADMIN_KEY})
        except Exception:
            pass  # 제휴사 서버가 안 떠 있으면 장애 해제는 건너뜀
    results = run_jobs_as_service()
    log.info(json.dumps({"event": "demo_reset", "by": c.p.username} | archived))
    return {"archived": archived, "jobs": results}


# ---------------------------------------------------------------- 고객상담: 상담 연결 큐
@app.get("/tickets")
def tickets(c: Caller = Depends(require("consult:read"))):
    from .agents.runner import STORE
    names = {cid: cu["name"] for cid, cu in customers().items()}
    out = []
    for t in STORE.tickets():
        reps = [{"run_id": r["run_id"], "vid": r["vid"], "headline": r["report"]["headline"], "published_at": r["published_at"]}
                for r in STORE.reports(t["customer_id"])]
        out.append(t | {"customer": names.get(t["customer_id"], ""), "reports": reps})
    return {"tickets": out}


class CloseIn(BaseModel):
    memo: str = Field("", max_length=300)


@app.post("/tickets/{tid}/close")
def close_ticket(tid: int, body: CloseIn, c: Caller = Depends(require("consult:write"))):
    from .agents.runner import STORE
    STORE.close_ticket(tid, body.memo, c.p.username)
    return {"ok": True}


# ---------------------------------------------------------------- 운영 콘솔
def _report() -> dict:
    p = ROOT / "eval" / "report.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


@app.get("/ops/overview")
def ops_overview(c: Caller = Depends(require("ops:read"))):
    from .a2a.client import BREAKERS, CALLS
    from .agents.runner import STORE
    from .chat.service import CACHE
    from .gateway.gateway import gateway
    from .mcp.servers import commerce_state
    from .ops import tracing
    from .ops.ledger import LEDGER
    rows = [r for r in STORE.list() if r["status"] != "archived"]   # 시연 초기화로 보관된 실행은 대시보드에서 뺀다(원장에는 남음)
    by_status: dict = {}
    for r in rows:
        by_status[r["status_label"]] = by_status.get(r["status_label"], 0) + 1
    by_verdict: dict = {}
    for r in rows:
        if r["verdict"]:
            by_verdict[r["verdict"]] = by_verdict.get(r["verdict"], 0) + 1
    g = gateway()
    lat = sorted(r["ms"] for r in rows if r["ms"])
    cs = commerce_state()
    return {"today": settings.today.isoformat(), "runs": len(rows), "by_status": by_status, "by_verdict": by_verdict,
            "p50_ms": lat[len(lat) // 2] if lat else 0, "p95_ms": lat[max(int(len(lat) * 0.95) - 1, 0)] if lat else 0,
            "cost": LEDGER.summary(), "cache": CACHE.stats(), "otel": tracing.otel_summary(),
            "gateway": {"calls": len(g.audit), "denied": sum(1 for a in g.audit if a["decision"] == "deny"), "security_events": len(g.security_events)},
            "a2a": {pid: {"breaker": b.state(), "calls": sum(1 for x in CALLS if x["partner"] == pid),
                          "failures": sum(1 for x in CALLS if x["partner"] == pid and x["status"] != "completed")} for pid, b in BREAKERS.items()},
            "commerce": {"published": len(cs["published"]), "contracts": len(cs["contracts"]), "refunds": len(cs["refunds"])},
            "feedback": STORE.feedback_summary(), "tickets": sum(1 for t in STORE.tickets() if t["status"] == "open"),
            "persistence": _persistence(),
            "last_jobs": state.last_jobs, "jobs": state.jobs_result, "worker": "on" if settings.worker_on else "off", "recent": _names(rows[:12])}


@app.get("/ops/gateway")
def ops_gateway(c: Caller = Depends(require("ops:read"))):
    from .gateway.gateway import gateway
    from .gateway.security import review_marketplace
    g = gateway()
    return {"registry": g.registry_view(), "attestation": g.attestation(), "audit": g.audit[-60:][::-1],
            "security_events": g.security_events[-30:][::-1], "marketplace": review_marketplace(), "per_min": g.per_min}


@app.get("/ops/a2a")
def ops_a2a(c: Caller = Depends(require("ops:read"))):
    from .a2a.client import BREAKERS, BY_PARTNER, CALLS, TRUST, A2AClient, Permanent, Transient
    from .agents.verdict import PARTNER_MODE
    out = {}
    for pid, kid in BY_PARTNER.items():
        skill = TRUST[kid]["allowed_skills"][0]
        try:
            card, err = A2AClient(pid).discover(skill), ""
        except (Permanent, Transient) as e:
            card, err = None, str(e)
        out[pid] = {"card": card, "error": err, "breaker": BREAKERS[pid].state(), "failures": BREAKERS[pid].failures,
                    "trust": {k: v for k, v in TRUST[kid].items() if k != "public_pem"}, "calls": [x for x in CALLS[::-1] if x["partner"] == pid][:12]}
    return {"partners": out, "mode": PARTNER_MODE["mode"]}


class FaultIn(BaseModel):
    partner: str = Field(pattern="^(yeoyucapital|ansiminsurance)$")
    mode: str = Field(pattern="^(none|slow|error503|bad_card|tampered_card)$")


def _partner_http(pid: str):
    import httpx

    from .a2a import client as a2ac
    injected = a2ac.TRANSPORT.get(pid)
    return (injected[0], injected[1]) if injected else (httpx.Client(timeout=4), a2ac.partner_url(pid))


@app.post("/ops/a2a/fault")
def ops_fault(body: FaultIn, c: Caller = Depends(require("ops:admin"))):
    """제휴사 장애 주입(시연용) — 운영자 step-up(ops:admin) 필요."""
    from .a2a.partners import ADMIN_KEY
    http, base = _partner_http(body.partner)
    r = http.post(f"{base}/admin/faults", json={"mode": body.mode}, headers={"X-Admin-Key": ADMIN_KEY})
    return {"partner": body.partner, "faults": r.json()}


class ModeIn(BaseModel):
    mode: str = Field(pattern="^(stream|poll|webhook)$")


@app.post("/ops/a2a/mode")
def ops_mode(body: ModeIn, c: Caller = Depends(require("ops:admin"))):
    from .agents.verdict import PARTNER_MODE
    PARTNER_MODE["mode"] = body.mode
    return PARTNER_MODE


@app.post("/ops/a2a/reset")
def ops_reset(c: Caller = Depends(require("ops:admin"))):
    from .a2a.client import BREAKERS
    for b in BREAKERS.values():
        b.reset()
    return {pid: b.state() for pid, b in BREAKERS.items()}


@app.get("/ops/commerce")
def ops_commerce(c: Caller = Depends(require("ops:read"))):
    from .agents.runner import STORE
    from .mcp.servers import commerce_state
    return commerce_state() | {"deals": STORE.deals()}


class CommerceFaultIn(BaseModel):
    mode: str = Field(pattern="^(none|contract_fail|price_change)$")
    vid: str = ""


@app.post("/ops/commerce/fault")
def ops_commerce_fault(body: CommerceFaultIn, c: Caller = Depends(require("ops:admin"))):
    """예약 saga 장애 주입: 예약 확정서 발급 실패(보상 시연) · 검증 뒤 공급사가 판매가를 올림(승인 무효 시연)."""
    from .mcp import servers
    servers.FAULTS["mode"] = "contract_fail" if body.mode == "contract_fail" else "none"
    if body.mode == "price_change" and body.vid in listings():
        servers.PRICE_OVERRIDE[body.vid] = listings()[body.vid]["price"] + 20
    if body.mode == "none":
        servers.PRICE_OVERRIDE.clear()
    return {"faults": servers.FAULTS, "price_override": servers.PRICE_OVERRIDE}


@app.get("/ops/costs")
def ops_costs(c: Caller = Depends(require("ops:read"))):
    from .ops.ledger import LEDGER, PRICES
    return LEDGER.summary() | {"prices": PRICES}


@app.get("/ops/quality")
def ops_quality(c: Caller = Depends(require("ops:read"))):
    from .agents.runner import STORE
    return {"report": _report(), "feedback": STORE.feedback_summary()}


@app.get("/ops/lake")
def ops_lake(c: Caller = Depends(require("report:read"))):
    from .lake.runtime import lake
    if c.p.role == "customer":
        raise HTTPException(403, "임직원 전용")
    L = lake()
    return {"layers": L.report.summary(), "documents": L.documents(c.p.max_class), "max_class": c.p.max_class,
            "chunks": sum(1 for x in L.chunks if CLASS_RANK[x.cls] <= CLASS_RANK[c.p.max_class]), "graph": L.graph.stats(),
            "rejected": L.graph.rejected[:10]}


class CypherIn(BaseModel):
    question: str = Field(min_length=2, max_length=200)


@app.post("/ops/kg")
def ops_kg(body: CypherIn, c: Caller = Depends(require("report:read"))):
    """관계 그래프 콘솔: 질문 → Text2Cypher → 읽기 전용 실행 → DOT. 열람 등급 밖 근거의 관계는 보이지 않는다."""
    from .domain import find_vehicles
    from .graph.cypher import run, text2cypher
    from .lake.runtime import lake
    if c.p.role == "customer":
        raise HTTPException(403, "임직원 전용")
    g = lake().graph
    out = [{"intent": i, "cypher": cy, "params": pa} | (lambda r: {"rows": r.rows, "evidence": r.evidence})(run(g, cy, pa, c.p.max_class))
           for i, cy, pa in text2cypher(body.question)]
    focus = g.find_entities_in(body.question) or [f"Package:{v}" for v in find_vehicles(json.dumps(out))][:4]
    hl = {f"Package:{row[k]}" if k.startswith("v.") else f"Alert:{row[k]}" for r in out for row in r["rows"] for k in row if k in ("v.id", "r.id")}
    return {"results": out, "dot": g.to_dot(focus or None, c.p.max_class, highlight=hl | set(focus)), "stats": g.stats()}


@app.get("/ops/graph")
def ops_graph(c: Caller = Depends(require("report:read"))):
    from .agents.runner import GRAPH
    g = GRAPH.get_graph()
    return {"nodes": [n for n in g.nodes if not n.startswith("__")],
            "edges": [{"from": e.source, "to": e.target, "conditional": e.conditional} for e in g.edges], "mermaid": g.draw_mermaid()}


@app.get("/audit")
def audit(c: Caller = Depends(require("audit:read"))):
    """품질감사(step-up): 서명·2차 확인·고객 결정 기록, 제3자 제공 내역, Gateway 감사 로그."""
    from .agents.runner import STORE
    from .gateway.gateway import gateway
    rows = STORE.list()
    decisions = [{"run_id": r["run_id"], "vid": r["vid"], "customer_id": r["customer_id"], **e} for r in rows for e in r["log"]]
    from .security.aserver import recent_audit   # 인가 서버가 남긴 로그인·권한 상승 기록
    return {"auth": recent_audit(), "decisions": decisions, "sharing": STORE.sharing(), "gateway": gateway().audit[-100:][::-1],
            "security_events": gateway().security_events[::-1], "appraisers": {r["vid"]: appraiser_of(r["vid"]) for r in rows}}


# ---------------------------------------------------------------- A2A 웹훅 수신
@app.post("/a2a/webhook")
async def a2a_webhook(request: Request):
    from .a2a.client import WEBHOOK_INBOX, verify_webhook
    raw = await request.body()
    if not verify_webhook(raw, request.headers.get("X-A2A-Signature", ""), request.headers.get("X-A2A-Partner", "")):
        raise HTTPException(401, "서명 검증 실패")
    body = json.loads(raw)
    WEBHOOK_INBOX[body["id"]] = body
    return {"ok": True}
