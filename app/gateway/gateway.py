"""MCP Gateway — 모든 에이전트 Tool 호출의 단일 관문. (Day068 Gateway, Day066 MCP 인가, Day069~070, Day071 위협 모델)

에이전트 ──▶ [토큰 검증(aud=Gateway) → 레지스트리 → Attestation → scope → 관계 → 위험도/승인 → 한도 → 호출 → 출력 정화 → 감사] ──▶ MCP 서버

- 신원 주입: '어디까지'(max_class)는 모델이 아니라 Gateway 가 토큰에서 넣는다. 모델이 max_class='restricted' 를 넣어도 덮어쓴다
  → 검증 에이전트는 공급 원가 대장(restricted)을 절대 검색할 수 없다(원가 노출 = 고지 준칙 제8조 위반)
- 관계 검사: customer.get_profile 은 토큰 주체가 그 고객 본인이거나, 그 고객의 요청을 처리하는 작업자·운영일 때만
- 고위험(commerce): 사람 승인 토큰(approval 클레임)이 있어야 한다
    · 발행(publish_report): 승인 클레임의 run_id·report_hash 가 인자와 같아야 → 서명 뒤 바뀐 검증서는 못 나간다
    · 거래(charge_deposit 등): run_id·vid·amount·report_hash·customer_id 가 같아야 → 다른 차·다른 금액 결제 불가
- 출력 정화: open world(외부 데이터·판매자 설명) Tool 결과의 지시문·스크립트를 걷어 내고 이벤트로 남긴다
"""
from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass, field

from ..config import settings
from ..domain import Principal
from ..ops import tracing
from ..security.tokens import TokenError, verify
from . import security as sec

SERVER_VERSION = "1.0.0"


@dataclass
class ToolEntry:
    server: str
    name: str
    scopes: set[str]
    capabilities: set[str] = field(default_factory=set)
    open_world: bool = False
    enabled: bool = True
    note: str = ""

    @property
    def key(self) -> str:
        return f"{self.server}.{self.name}"

    @property
    def risk(self) -> tuple[int, str]:
        return sec.risk_score(self.capabilities)


DEAL = {"commerce:deal"}
REGISTRY = [
    ToolEntry("knowledge", "search_docs", {"kb:internal"}),
    ToolEntry("knowledge", "get_chunk", {"kb:internal"}),
    ToolEntry("knowledge", "graph_query", {"kb:internal"}),
    ToolEntry("inventory", "search_listings", {"inventory:read"}),
    ToolEntry("inventory", "get_listing", {"inventory:read"}, open_world=True),
    ToolEntry("history", "get_inspection", {"history:read"}),
    ToolEntry("history", "get_recalls", {"history:read"}),
    ToolEntry("history", "get_service_history", {"history:read"}),
    ToolEntry("history", "get_insurance_history", {"history:read"}, open_world=True),
    ToolEntry("pricing", "get_comps", {"pricing:read"}, open_world=True),
    ToolEntry("pricing", "fair_price", {"pricing:read"}),
    ToolEntry("pricing", "tco", {"pricing:read"}),
    ToolEntry("policy", "check_text", {"policy:check"}),
    ToolEntry("policy", "score_verdict", {"policy:check"}),
    ToolEntry("policy", "fit", {"policy:check"}),
    ToolEntry("customer", "get_profile", {"customer:read"}, {"pii"}),
    ToolEntry("commerce", "publish_report", {"commerce:publish"}, {"external_send", "pii", "irreversible"}, open_world=True),
    ToolEntry("commerce", "hold_vehicle", DEAL, {"write", "pii"}),
    ToolEntry("commerce", "charge_deposit", DEAL, {"payment", "pii", "irreversible"}, open_world=True),
    ToolEntry("commerce", "issue_contract", DEAL, {"write", "pii", "third_party"}),
    ToolEntry("commerce", "refund_deposit", DEAL, {"payment"}),
    ToolEntry("commerce", "release_hold", DEAL, {"write"}),
]
APPROVAL_BOUND = {"publish_report": ("run_id", "report_hash"), "charge_deposit": ("run_id", "vid", "amount", "report_hash", "customer_id"),
                  "hold_vehicle": ("run_id", "vid", "price"), "issue_contract": ("run_id", "vid")}


class GatewayError(Exception):
    def __init__(self, code: str, desc: str):
        super().__init__(desc)
        self.code, self.desc = code, desc


class Gateway:
    def __init__(self, per_min: int | None = None):
        self.audience = settings.gateway_aud
        self.per_min = per_min or settings.gateway_per_min
        self.registry = {e.key: e for e in REGISTRY}
        self.audit: list[dict] = []
        self.security_events: list[dict] = []
        self._counts: dict[str, list[float]] = {}
        self._lock = threading.Lock()
        self.approved_fp: dict[str, str] = {}
        self.current_fp: dict[str, str] = {}
        self.attest()

    # ------------------------------------------------------------------ Attestation (Day069)
    def _server_fp(self, server: str, tools: list[dict]) -> str:
        defs = [{"name": t["name"], "description": t["description"], "params": t["params"], "destructive": t["destructive"]}
                for t in tools if t["server"] == server]
        return sec.fingerprint(server, SERVER_VERSION, defs)

    def attest(self) -> dict:
        """보안 검토 기준 지문(approved_servers.json)과 지금 서버 지문을 비교한다. 바뀐 서버의 Tool 은 끈다."""
        from pathlib import Path

        from ..mcp.servers import SERVERS, describe
        tools = describe()
        self.current_fp = {s: self._server_fp(s, tools) for s in SERVERS}
        p = Path(__file__).with_name("approved_servers.json")
        self.approved_fp = json.loads(p.read_text(encoding="utf-8")) if p.exists() else dict(self.current_fp)
        for e in self.registry.values():
            ok = self.approved_fp.get(e.server) == self.current_fp.get(e.server)
            e.enabled = ok
            e.note = "" if ok else "서버 지문 변경 — 보안 재검토 전까지 비활성"
        return self.attestation()

    def attestation(self) -> dict:
        return {s: {"approved": self.approved_fp.get(s, "")[:12], "current": fp[:12],
                    "status": "trusted" if self.approved_fp.get(s) == fp else ("unknown" if s not in self.approved_fp else "changed")}
                for s, fp in self.current_fp.items()}

    # ------------------------------------------------------------------ 목록·한도
    def list_tools(self, token: str) -> list[str]:
        _, claims = verify(token, audience=self.audience)
        granted = set(claims.get("scope", "").split())
        return sorted(k for k, e in self.registry.items() if e.enabled and e.scopes <= granted)

    def _rate_ok(self, user: str, now: float) -> bool:
        with self._lock:
            window = [t for t in self._counts.get(user, []) if now - t < 60]
            if len(window) >= self.per_min:
                self._counts[user] = window
                return False
            window.append(now)
            self._counts[user] = window
            return True

    # ------------------------------------------------------------------ 호출
    def call(self, token: str, tool: str, args: dict, run_id: str = "") -> object:
        from ..mcp.servers import call as mcp_call
        t0 = time.perf_counter()
        entry = self.registry.get(tool)
        user, actor, decision, reason, flags = "anonymous", "", "deny", "", []
        with tracing.span(f"tool:{tool}", "tool", tool=tool) as attrs:
            try:
                try:
                    p, claims = verify(token, audience=self.audience)
                except TokenError as e:
                    raise GatewayError("invalid_token", e.desc) from None
                user, actor = p.username, (claims.get("act") or {}).get("sub", "")
                if not entry:
                    raise GatewayError("unknown_tool", "등록되지 않은 Tool")
                if not entry.enabled:
                    raise GatewayError("disabled", entry.note or "비활성화된 Tool")
                if not entry.scopes <= set(p.scope):
                    raise GatewayError("insufficient_scope", f"권한(scope) 부족: {' '.join(sorted(entry.scopes - set(p.scope)))}")
                args = self._inject(entry, p, claims, args)
                if entry.server == "commerce":
                    self._check_approval(entry, claims, args)
                if not self._rate_ok(user, time.time()):
                    raise GatewayError("rate_limited", f"호출 한도 초과(분당 {self.per_min}회)")
                result = mcp_call(entry.server, entry.name, args)
                if entry.open_world:
                    result = sec.sanitize(result, flags)
                    if flags:
                        self._security("output_sanitized", tool, user, run_id, sorted(set(flags)))
                decision = "allow"
                return result
            except GatewayError as e:
                reason = f"{e.code}: {e.desc}"
                attrs["denied"] = reason
                if e.code in ("insufficient_scope", "approval_mismatch", "relationship", "approval_required"):
                    self._security(e.code, tool, user, run_id, [e.desc])
                raise
            finally:
                attrs.update(decision=decision, risk=entry.risk[1] if entry else "")
                self._log({"ts": time.strftime("%H:%M:%S"), "user": user, "actor": actor, "tool": tool, "decision": decision,
                           "reason": reason, "risk": entry.risk[1] if entry else "-", "args": sorted(k for k in args if not k.startswith("_")),
                           "run_id": run_id, "sanitized": sorted(set(flags)), "ms": round((time.perf_counter() - t0) * 1000, 1)})

    def _inject(self, entry: ToolEntry, p: Principal, claims: dict, args: dict) -> dict:
        args = dict(args)
        if entry.server == "knowledge":
            args["max_class"] = "internal" if "kb:internal" in p.scope else "public"   # 모델이 넣은 값은 무시(restricted 불가)
        if entry.key == "customer.get_profile":
            cid = args.get("customer_id", "")
            if not (p.role in ("service", "ops") or (p.role == "customer" and p.customer_id == cid)
                    or cid in (claims.get("on_behalf") or [])):
                raise GatewayError("relationship", f"{p.username} 은(는) 고객 {cid} 의 정보를 볼 수 없습니다")
        return args

    @staticmethod
    def _check_approval(entry: ToolEntry, claims: dict, args: dict) -> None:
        appr = claims.get("approval")
        if not appr:
            raise GatewayError("approval_required", "고위험 Tool: 사람 승인 토큰이 필요합니다")
        want = "publish" if entry.name == "publish_report" else "deal"
        if appr.get("kind") != want:
            raise GatewayError("approval_mismatch", f"이 Tool 에 맞지 않는 승인 토큰입니다({appr.get('kind')})")
        for k in APPROVAL_BOUND.get(entry.name, ("run_id",)):
            if k in args and str(appr.get(k)) != str(args.get(k)):
                msg = {"report_hash": "서명·승인 뒤 검증서 내용이 바뀌었습니다 — 다시 승인받아야 합니다",
                       "amount": "승인한 금액과 다른 결제입니다", "vid": "승인한 상품과 다른 상품입니다",
                       "price": "승인한 판매가와 다릅니다", "customer_id": "승인한 고객과 다른 고객입니다"}.get(k, "승인한 실행과 다릅니다")
                raise GatewayError("approval_mismatch", msg)

    def _security(self, kind: str, tool: str, user: str, run_id: str, detail: list) -> None:
        ev = {"ts": time.strftime("%H:%M:%S"), "kind": kind, "tool": tool, "user": user, "run_id": run_id, "detail": detail}
        with self._lock:
            self.security_events.append(ev)
        tracing.event(f"security:{kind}", "guard", tool=tool, detail=", ".join(map(str, detail))[:160])

    def _log(self, rec: dict) -> None:
        with self._lock:
            self.audit.append(rec)
        try:
            with (settings.state_dir / "gateway_audit.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        except OSError:
            pass

    def registry_view(self) -> list[dict]:
        from ..mcp.servers import describe
        meta = {f"{t['server']}.{t['name']}": t for t in describe()}
        out = []
        for k, e in self.registry.items():
            score, level = e.risk
            m = meta.get(k, {})
            out.append({"tool": k, "scopes": " ".join(sorted(e.scopes)), "risk": level, "score": score,
                        "approval": "사람 승인 토큰" if e.server == "commerce" else ("기록" if level == "medium" else "자동"),
                        "open_world": e.open_world, "read_only": m.get("read_only", False), "enabled": e.enabled,
                        "description": m.get("description", ""), "note": e.note})
        return out


_gw: dict = {"g": None}


def gateway() -> Gateway:
    if _gw["g"] is None:
        _gw["g"] = Gateway()
    return _gw["g"]
