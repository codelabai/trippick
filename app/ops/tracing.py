"""관측성: 실행 트리(run tree) + OpenTelemetry 스팬. (Day085 LangSmith 스타일 추적, Day086 OTel, Day111)

에이전트 실행 하나(검증 1건) = 트레이스 하나. 노드·Tool·LLM·A2A 호출이 부모-자식 트리로 쌓인다.
- 실행 트리는 화면(운영 콘솔 워터폴)과 평가(Step/Plan 채점, Day081)가 같이 쓴다
- 실행이 끝나면 같은 트리를 OTel 스팬으로 내보낸다(GenAI 의미 규약: gen_ai.request.model, gen_ai.usage.*).
  기본은 메모리 수집기, 운영에서는 OTLP 수집기(Collector)로 바꾸면 Jaeger·Grafana Tempo·Langfuse 로 볼 수 있다
노드는 LangGraph 실행 스레드에서 돌아가므로 '현재 부모'는 contextvar 로 스레드마다 둔다.
"""
from __future__ import annotations

import contextvars
import json
import threading
import time
import uuid
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field

from opentelemetry import trace as ot
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from ..config import settings

EXPORTER = InMemorySpanExporter()
PROVIDER = TracerProvider()
PROVIDER.add_span_processor(SimpleSpanProcessor(EXPORTER))
OTEL = PROVIDER.get_tracer("trippick")

_current: contextvars.ContextVar[tuple[str, str] | None] = contextvars.ContextVar("trippick_run", default=None)
_lock = threading.Lock()


@dataclass
class Run:
    id: str
    trace_id: str
    parent: str | None
    name: str
    kind: str                      # chain / node / tool / llm / a2a / guard / human
    start: float
    end: float | None = None
    status: str = "ok"
    attrs: dict = field(default_factory=dict)

    @property
    def ms(self) -> float:
        return round(((self.end or time.time()) - self.start) * 1000, 1)


TRACES: dict[str, list[Run]] = {}


def start_trace(trace_id: str, name: str, **attrs) -> str:
    with _lock:
        TRACES.setdefault(trace_id, [])
    rid = _add(trace_id, None, name, "chain", attrs)
    return rid


def _add(trace_id: str, parent: str | None, name: str, kind: str, attrs: dict) -> str:
    r = Run(uuid.uuid4().hex[:10], trace_id, parent, name, kind, time.time(), attrs=dict(attrs))
    with _lock:
        TRACES.setdefault(trace_id, []).append(r)
    return r.id


def _get(trace_id: str, rid: str) -> Run | None:
    return next((r for r in TRACES.get(trace_id, []) if r.id == rid), None)


def root_of(trace_id: str) -> str | None:
    runs = TRACES.get(trace_id) or []
    return runs[0].id if runs else None


@contextmanager
def bind(trace_id: str, parent: str | None = None):
    """노드 함수 안에서 '현재 트레이스'를 정한다. parent 가 없으면 루트 아래에 붙는다."""
    tok = _current.set((trace_id, parent or root_of(trace_id) or ""))
    try:
        yield
    finally:
        _current.reset(tok)


@contextmanager
def span(name: str, kind: str = "node", **attrs):
    """현재 트레이스 아래에 자식 실행을 만든다. 트레이스 밖이면 아무것도 하지 않는다."""
    cur = _current.get()
    if not cur:
        yield {}
        return
    trace_id, parent = cur
    rid = _add(trace_id, parent or None, name, kind, attrs)
    run = _get(trace_id, rid)
    tok = _current.set((trace_id, rid))
    try:
        yield run.attrs
    except Exception as e:
        run.status, run.attrs["error"] = "error", f"{type(e).__name__}: {e}"[:200]
        raise
    finally:
        run.end = time.time()
        _current.reset(tok)


def event(name: str, kind: str = "guard", **attrs) -> None:
    with span(name, kind, **attrs):
        pass


def end_trace(trace_id: str, status: str = "ok", **attrs) -> None:
    runs = TRACES.get(trace_id) or []
    if not runs:
        return
    root = runs[0]
    root.end, root.status = time.time(), status
    root.attrs.update(attrs)
    _export_otel(runs)
    save(trace_id)


def mark_open(trace_id: str) -> None:
    """HITL 대기 중: 루트를 '대기'로 표시만 하고 끝내지 않는다."""
    runs = TRACES.get(trace_id) or []
    if runs:
        runs[0].status = "waiting"
        save(trace_id)


def _export_otel(runs: list[Run]) -> None:
    """실행 트리를 OTel 스팬으로 재생해 내보낸다(부모 컨텍스트·시작/끝 시각 그대로)."""
    spans = {}
    for r in sorted(runs, key=lambda x: x.start):
        ctx = ot.set_span_in_context(spans[r.parent]) if r.parent in spans else None
        attrs = {"trippick.kind": r.kind, "trippick.trace": r.trace_id}
        for k, v in r.attrs.items():
            key = {"model": "gen_ai.request.model", "tokens_in": "gen_ai.usage.input_tokens",
                   "tokens_out": "gen_ai.usage.output_tokens"}.get(k, f"trippick.{k}")
            if isinstance(v, (str, int, float, bool)):
                attrs[key] = v
        s = OTEL.start_span(r.name, context=ctx, start_time=int(r.start * 1e9), attributes=attrs)
        spans[r.id] = s
    for r in runs:
        if r.id in spans:
            if r.status == "error":
                spans[r.id].set_status(ot.Status(ot.StatusCode.ERROR))
            spans[r.id].end(end_time=int((r.end or time.time()) * 1e9))


def tree(trace_id: str) -> list[dict]:
    """워터폴용: 깊이·시작 오프셋·길이."""
    runs = TRACES.get(trace_id) or load(trace_id)
    if not runs:
        return []
    t0 = runs[0].start
    depth = {runs[0].id: 0}
    out = []
    for r in sorted(runs, key=lambda x: x.start):
        d = depth.get(r.parent, -1) + 1 if r.parent else 0
        depth[r.id] = d
        out.append({"id": r.id, "parent": r.parent, "name": r.name, "kind": r.kind, "depth": d, "status": r.status,
                    "offset_ms": round((r.start - t0) * 1000, 1), "ms": r.ms, "attrs": r.attrs})
    return out


def save(trace_id: str) -> None:
    d = settings.state_dir / "traces"
    d.mkdir(exist_ok=True)
    (d / f"{trace_id}.json").write_text(json.dumps([asdict(r) for r in TRACES.get(trace_id, [])], ensure_ascii=False),
                                       encoding="utf-8")


def load(trace_id: str) -> list[Run]:
    p = settings.state_dir / "traces" / f"{trace_id}.json"
    if not p.exists():
        return []
    runs = [Run(**r) for r in json.loads(p.read_text(encoding="utf-8"))]
    TRACES[trace_id] = runs
    return runs


def otel_summary() -> dict:
    spans = EXPORTER.get_finished_spans()
    kinds: dict[str, int] = {}
    for s in spans:
        k = s.attributes.get("trippick.kind", "?")
        kinds[k] = kinds.get(k, 0) + 1
    return {"spans": len(spans), "by_kind": kinds,
            "genai_spans": sum(1 for s in spans if "gen_ai.request.model" in s.attributes)}
