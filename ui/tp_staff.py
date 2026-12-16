"""임직원 콘솔 '검증 라인' — 여행 검증 컨설턴트 서명 · 품질감사 · 고객상담 · 운영. (Day106 HITL 화면, Day107, Day111 관측)

메뉴는 상단바(tp_shell.STAFF_NAV)에 있고, 운영 콘솔의 7개 화면은 운영 콘솔 안의 하위 탭(segmented control)으로 고른다
— st.tabs 는 모든 탭을 매번 그리므로(API 7번 호출) 고른 화면만 그리도록 했다.
"""
from __future__ import annotations

import datetime as dt

import streamlit as st

from tp_client import DEMO, DEMO_PASSWORD, api, get, ss, step_up
from tp_kit import (REF_RE, STATUS_TONE, avatar, card, checklist, empty_state, esc, graph_dot, hbars, html, icon, kdate, kpi, kpis, page_head, pill,
                    ref_table, report, stagebar, table, tcode, timeline, verdict_pill, waterfall)

COLS = [("서명 대기", ("pending_appraiser", "running"), "signature", "text-amber"), ("품질감사", ("pending_audit",), "shield-halved", "text-violet"),
        ("발행 · 고객 결정", ("published",), "paper-plane", "text-leaf"), ("완료", ("reserved", "declined", "reserve_failed", "rejected", "failed"), "flag-checkered", "text-sub")]
OPS_TABS = ["대시보드", "Gateway · 보안", "A2A 제휴사", "거래 · saga", "비용", "품질 · Release Gate", "Lake · 관계 그래프"]
BREAKER_KO = {"closed": "정상", "open": "차단", "half_open": "시험"}
PARTNER_KO = {"yeoyucapital": "여유캐피탈", "ansiminsurance": "안심여행보험"}


def staff_view() -> None:
    {"line": page_line, "auditq": page_line, "trace": page_trace, "audit": page_audit, "tickets": page_tickets, "ops": page_ops}.get(ss.page, page_line)()


# ======================================================================= 검증 라인 (칸반) + 검토 작업대
def page_line() -> None:
    role = ss.user["role"]
    audit_q = ss.page == "auditq"
    runs = (get("/runs", {}) or {}).get("runs", [])
    cnt = {n: sum(1 for r in runs if r["status"] in sts) for n, sts, *_ in COLS}
    sub = {"appraiser": "내 지점 상품의 검증서만 보입니다. AI 가 쓴 검증서의 근거를 확인하고 서명하세요 — 서명하는 순간에만 발행 권한(60초 승인 토큰)이 생깁니다.",
           "auditor": "비추천·중대 위험·자연재해·판독 불가·감사 만료 검증은 컨설턴트 서명 뒤 품질감사가 한 번 더 확인합니다. 영업이 검증을 바꾸지 못하게 하는 독립 확인입니다.",
           "counselor": "고객 상담에 필요한 검증서를 읽기 전용으로 봅니다.", "ops": "전 지점 검증 라인 현황입니다."}[role]
    title = "품질감사 2차 확인" if audit_q else "검증서 조회" if role == "counselor" else "검증 라인"
    page_head("VERIFICATION LINE", title, sub, pill(f"서명 대기 {cnt['서명 대기']}", "amber", True) + pill(f"품질감사 {cnt['품질감사']}", "violet", True)
              + pill(f"전체 {len(runs)}", "gray"))
    if not runs:
        empty_state("inbox", "검증 실행이 없습니다", "고객이 검증을 요청하거나 밤사이 요청이 처리되면 이곳에 쌓입니다.")
        return
    if ss.sel not in {r["run_id"] for r in runs}:
        first = next((r for r in runs if r["status"] == ("pending_audit" if audit_q else "pending_appraiser")), runs[0])
        ss.sel = first["run_id"]
    for col, (name, sts, ic, tone) in zip(st.columns(len(COLS), gap="small"), COLS):
        items = [r for r in runs if r["status"] in sts]
        with col, st.container(key=f"lane-{sts[0]}"):
            html(f'<div class="flex items-center justify-between px-1 pb-1"><b class="text-[.84rem] text-ink">{icon(ic, "mr-1.5 " + tone)}{name}</b>'
                 f'<span class="rounded-full bg-white px-2 text-[.74rem] font-bold text-sub">{len(items)}</span></div>')
            if not items:
                html('<div class="rounded-xl border border-dashed border-line py-6 text-center text-[.78rem] text-muted">비어 있음</div>')
            for r in items[:8]:
                sel = r["run_id"] == ss.sel
                with st.container(key=f"{'ksel' if sel else 'kc'}-{r['run_id']}"):
                    badges = verdict_pill(r["verdict"], r["score"]) + (pill(f"재작성 {r['revisions']}", "sky") if r["revisions"] else "") \
                        + (pill("2차", "violet") if r["needs_audit"] else "")
                    html(f'''<div class="flex items-center justify-between gap-2">{tcode(r["vid"], True)}<span class="text-[.72rem] text-sub">{esc(r["branch"])}</span></div>
                      <div class="mt-1.5 text-[.88rem] font-extrabold leading-snug text-night">{esc(r["model"])}</div>
                      <div class="mt-0.5 text-[.74rem] text-sub">{icon("user", "mr-1")}{esc(r["customer"])} · {esc(r["status_label"])} · {esc(r["mode"])}</div>
                      <div class="mt-2 flex flex-wrap gap-1">{badges}</div>''')
                    if not sel and st.button("열기", key=f"open_{r['run_id']}", type="tertiary", icon=":material/open_in_new:"):
                        ss.sel = r["run_id"]
                        st.rerun()
    workbench(ss.sel)


def workbench(run_id: str) -> None:
    v = get(f"/runs/{run_id}")
    if not v:
        return
    d, refs = v.get("draft"), v.get("refs", {})
    html(f'''<div class="mt-4 flex flex-wrap items-center gap-2.5 border-t border-line pt-5">{tcode(v["vid"])}
      <b class="text-lg text-night">{esc(v["listing"].get("model", ""))} {v["listing"].get("year", "")}년 시즌</b>
      <span class="text-[.8rem] text-sub">고객 {esc(v["customer"])} · 담당 {esc(v["appraiser_name"])} · <span class="font-mono">{esc(v["run_id"])}</span></span></div>''')
    a, b = st.columns([1.6, 1], gap="large")
    with a:
        html(f'<div class="mb-2 text-[.8rem] text-sub">{icon("eye", "mr-1.5")}고객이 받게 될 검증서 그대로입니다(서명 전에는 고객에게 보이지 않음)</div>')
        html(report(d, refs, {}) if d else "<div class='tp-card text-center text-sub'>검증서 초안이 아직 없습니다(작성 중)</div>")
        with st.expander(f"근거 원장 {len(refs)}건 — 등급·출처·신뢰도", icon=":material/library_books:"):
            html(ref_table(refs))
    with b:
        with st.container(key="card-review"):
            html(f'<div class="flex flex-wrap items-center justify-between gap-2"><h3 class="font-extrabold text-night">{icon("list-check", "mr-1.5 text-teal")}검증 패널</h3>'
                 f'{pill(v["status_label"], STATUS_TONE.get(v["status"], "gray"), True)}</div>{stagebar(v["status"], bool(v["needs_audit"]))}'
                 f'<div class="mt-2">{checklist(v.get("issues", []))}</div>')
            vd = v.get("verdict") or {}
            if vd.get("second_check"):
                html(f'<div class="text-[.8rem] text-sub">{pill("품질감사 2차", "violet")} 사유: {esc(", ".join(vd["second_check"]))}</div>')
            actions(v)
        qs = v.get("quotes") or {}
        chips = "".join(pill(f"{'할부' if k == 'loan' else '보험'} {q.get('status')}", "green" if q.get("status") == "completed" else "red") for k, q in qs.items())
        html(f'''<div class="tp-card"><h3 class="font-extrabold text-night">{icon("robot", "mr-1.5 text-teal")}에이전트 기록</h3>
          <div class="mt-2 flex flex-wrap gap-1.5">{chips or pill("견적 동의 없음", "gray")}{pill("외부 데이터 포함", "violet") if v.get("tainted") else ""}
            {pill(f"비용 ${v.get('cost_usd', 0):.4f}", "gray")}{pill(f"{v.get('ms', 0) / 1000:.1f}초", "gray")}</div>
          <div class="mt-3 text-[.74rem] font-extrabold tracking-wider text-sub">계획</div>{"".join(f'<div class="text-[.8rem] text-ink">· {esc(s)}</div>' for s in v.get("plan", []))}
          <div class="mt-3 text-[.74rem] font-extrabold tracking-wider text-sub">진행</div>{timeline(v.get("history", []))}</div>''')


def actions(v: dict) -> None:
    role, p = ss.user["role"], v.get("pending")
    if not p:
        msg = {"reserved": "고객이 예약을 마쳤습니다", "declined": "고객이 예약을 미뤘습니다", "rejected": "반려된 검증입니다",
               "reserve_failed": "예약 실패 — saga 보상 완료"}.get(v["status"], v["status_label"])
        html(f'<div class="rounded-xl bg-foam px-4 py-3 text-[.84rem] text-ink">{icon("circle-info", "mr-1.5 text-teal")}{esc(msg)}</div>')
        return
    if p["stage"] == "customer":
        html(f'<div class="rounded-xl bg-leaf-soft px-4 py-3 text-[.84rem] text-leaf">{icon("paper-plane", "mr-1.5")}검증서 발행 완료 — 고객의 예약 결정을 기다리는 중입니다</div>')
        return
    if not ((p["stage"] == "appraiser" and role == "appraiser") or (p["stage"] == "audit" and role == "auditor")):
        html(f'<div class="rounded-xl bg-foam px-4 py-3 text-[.84rem] text-sub">{icon("lock", "mr-1.5")}'
             f'{"담당 검증 컨설턴트 서명" if p["stage"] == "appraiser" else "품질감사 2차 확인"} 대기 중입니다 — 담당자만 결정할 수 있습니다.</div>')
        return
    rid = v["run_id"]
    comment = st.text_area("메모(감사 로그에 남고 고객에게 보이지 않음)", key=f"cm_{rid}", height=70)
    label = "서명하고 발행" if (p["stage"] == "audit" or not v["needs_audit"]) else "서명 → 품질감사 요청"
    if st.button(label, key=f"ap_{rid}", type="primary", width="stretch", icon=":material/draw:"):
        decide(rid, {"action": "approve", "comment": comment})
    if p["stage"] == "audit":
        if st.button("반려", key=f"arj_{rid}", width="stretch", icon=":material/block:"):
            decide(rid, {"action": "reject", "comment": comment or "품질감사 반려"})
        return
    with st.container(horizontal=True):
        if st.button("재작성 요청", key=f"rv_{rid}", icon=":material/edit_note:"):
            decide(rid, {"action": "revise", "comment": comment})
        if st.button("반려", key=f"rj_{rid}", icon=":material/block:"):
            decide(rid, {"action": "reject", "comment": comment or "컨설턴트 반려"})
    with st.expander("컨설턴트 의견 추가 · 문장 수정 — 수정 후 자동 재검증", icon=":material/rate_review:"):
        note = st.text_input("컨설턴트 의견(검증서 끝에 붙음)", key=f"nt_{rid}", placeholder="예: 공급사 확인 결과 대체 일정 확보됨")
        d = v["draft"]
        opts = {f"{k}:{i}": f"{k}:{i} · {REF_RE.sub('', ln['text'])[:40]}" for k, ls in d["sections"].items() for i, ln in enumerate(ls)}
        key = st.selectbox("고칠 문장(선택)", ["(없음)"] + list(opts), format_func=lambda k: opts.get(k, k), key=f"ek_{rid}")
        new = ""
        if key != "(없음)":
            s, i = key.split(":")
            new = st.text_area("새 문장(근거 번호 [ID] 를 지우면 검증에서 걸립니다)", value=d["sections"][s][int(i)]["text"], key=f"ev_{rid}_{key}", height=90)
        if st.button("반영하고 재검증", key=f"ed_{rid}", icon=":material/published_with_changes:"):
            edits = ({"lines": {key: new}} if key != "(없음)" else {}) | ({"note": note} if note else {})
            decide(rid, {"action": "edit", "edits": edits, "comment": comment})


def decide(run_id: str, body: dict) -> None:
    with st.spinner("처리 중…"):
        r = api("POST", f"/runs/{run_id}/decision", json=body)
    if r.status_code != 200:
        st.error(f"{r.status_code} — {r.json().get('detail')}")
        return
    v = r.json()
    ss.flash = {"published": f"서명했습니다 — 검증서 {(v.get('result') or {}).get('report_id', '')} 발행(승인 토큰의 검증서 지문 일치)",
                "pending_audit": "서명했습니다 — 품질감사 2차 확인으로 넘겼습니다", "rejected": "반려했습니다",
                "pending_appraiser": "다시 작성·검증했습니다 — 검증 패널을 확인하세요"}.get(v["status"], v["status_label"])
    st.rerun()


# ======================================================================= 실행 추적
def page_trace() -> None:
    runs = (get("/runs", {}) or {}).get("runs", [])
    page_head("TRACE", "실행 추적", "검증 1건 = 트레이스 1개. 노드·Tool·LLM·A2A 호출의 순서와 시간을 워터폴로 봅니다(LangSmith 스타일 · OTel 스팬으로도 내보냄).")
    if not runs:
        empty_state("route", "실행 기록이 없습니다", "검증이 실행되면 추적이 쌓입니다.")
        return
    ids = [r["run_id"] for r in runs]
    label = {r["run_id"]: f"{r['run_id']} · {r['vid']} {r['model']} · {r['customer']} · {r['status_label']}" for r in runs}
    pick = st.selectbox("실행", ids, index=ids.index(ss.sel) if ss.sel in ids else 0, format_func=label.get)
    t = (get(f"/runs/{pick}/trace", {}) or {}).get("tree", [])
    g = get("/ops/graph", {}) or {}
    with st.container(key="card-graph"):
        html(f'<h3 class="font-extrabold text-night">{icon("diagram-project", "mr-1.5 text-teal")}에이전트 흐름도(LangGraph)</h3>'
             '<p class="text-[.76rem] text-sub">점선 = 조건 분기 · 코랄 테두리 = 사람 결정(interrupt) · 초록 = 다른 회사 에이전트(A2A) · 청록 = 이 실행에서 돈 노드</p>')
        st.graphviz_chart(graph_dot(g.get("edges", []), {r["name"].split(":", 1)[1] for r in t if r["kind"] == "node"}), width="stretch")
    tools, llm = [r for r in t if r["kind"] == "tool"], [r for r in t if r["kind"] == "llm"]
    html(kpis([kpi("스팬", str(len(t))), kpi("노드 실행", str(sum(r["kind"] == "node" for r in t))),
               kpi("Tool 호출", str(len(tools)), f"거부 {sum(1 for r in tools if r['attrs'].get('denied'))}"),
               kpi("LLM 호출", str(len(llm)), f"토큰 {sum(r['attrs'].get('tokens_in', 0) + r['attrs'].get('tokens_out', 0) for r in llm):,}"),
               kpi("A2A", str(sum(r["kind"] == "a2a" for r in t))),
               kpi("보안 이벤트", str(sum(r["kind"] == "guard" and r["name"].startswith("security") for r in t)))]))
    html(waterfall(t))


# ======================================================================= 감사 로그 (step-up)
def page_audit() -> None:
    page_head("AUDIT LOG", "감사 로그", "서명·2차 확인·고객 결정 기록, 개인정보 제3자 제공 내역, Gateway Tool 호출 감사. 로그인 때는 받지 않는 audit:read 권한이 필요합니다(step-up).")
    r = api("GET", "/audit")
    if r.status_code == 403:
        with st.container(key="card-stepup"):
            html(f'''<div class="flex items-center gap-3"><span class="flex h-12 w-12 items-center justify-center rounded-full bg-rose-soft text-lg text-rose">{icon("lock")}</span>
              <div><b class="text-night">{pill("403 insufficient_scope", "red")} 권한이 더 필요합니다</b>
              <p class="mt-1 text-[.82rem] text-sub">품질감사도 로그인 때는 감사 열람 권한을 받지 않습니다(최소 권한). 필요할 때만 권한을 올려 새 토큰을 받습니다.</p></div></div>
              <div class="tp-code-block">WWW-Authenticate: {esc(r.headers.get("www-authenticate", ""))}</div>''')
            stepup_form("audit:read", "audit")
        return
    a = r.json()
    html(card("결정 기록", table(["시각", "실행", "패키지", "단계", "동작", "누가", "메모"],
                                [[esc(x.get("ts", "")), esc(x["run_id"]), esc(x["vid"]), esc(x.get("stage", "")), esc(x.get("action", "")),
                                  esc(x.get("by", "")), esc(x.get("comment", ""))] for x in a["decisions"][:60]]), "gavel"))
    html(card("개인정보 제3자 제공 내역(전체)", table(["시각", "실행", "고객", "제휴사", "목적", "보낸 항목", "결과"], [
        [dt.datetime.fromtimestamp(x["ts"]).strftime("%m-%d %H:%M"), esc(x["run_id"]), esc(x["customer_id"]), esc(x["provider"]), esc(x["purpose"]),
         f"<span class='text-sub'>{esc(', '.join(x['fields']))}</span>", esc(x["status"])] for x in a["sharing"][:40]]), "user-shield"))
    html(auth_table(a.get("auth", [])[:60]))
    html(audit_table(a["gateway"][:60]))


AUTH_EVENT = {"login": ("로그인", "green"), "step_up": ("권한 상승", "violet"), "login_failed": ("실패", "amber"),
              "login_locked": ("잠금 중 시도", "red"), "login_wrong_entry": ("다른 입구", "red")}


def auth_table(rows: list[dict]) -> str:
    """인가 서버가 남긴 로그인·권한 상승 기록(비밀번호·토큰은 남기지 않는다)."""
    return card("로그인 · 권한 상승 기록", table(["시각", "아이디", "이벤트", "로그인 창", "내용"], [
        [esc(x["ts"]), esc(x["user"]), pill(*AUTH_EVENT.get(x["event"], (x["event"], "gray"))), f"<code>{esc(x.get('client', ''))}</code>",
         esc(x.get("scope", "")) + (pill("이번 실패로 잠김", "red") if x.get("locked") else "")] for x in rows]), "key")


def audit_table(rows: list[dict]) -> str:
    return card("Gateway 감사 로그", table(["시각", "주체", "대리", "Tool", "결정", "위험", "정화", "ms"], [
        [esc(x["ts"]), esc(x["user"]), esc(x.get("actor", "")), f"<code>{esc(x['tool'])}</code>",
         f"{pill('허용', 'green') if x['decision'] == 'allow' else pill('거부', 'red')} <span class='text-sub'>{esc(x.get('reason', ''))}</span>",
         esc(x["risk"]), esc(",".join(x.get("sanitized", []))), str(x["ms"])] for x in rows]), "door-open")


# ======================================================================= 고객상담: 상담 연결 큐
def page_tickets() -> None:
    ts = (get("/tickets", {}) or {}).get("tickets", [])
    page_head("SUPPORT", "상담 연결", "AI 챗이 '가격 협상·상담원 연결' 요청을 넘긴 대화입니다. 대화 기록과 고객의 검증서를 함께 보고 처리합니다(연락처는 마스킹되어 있음).",
              pill(f"대기 {sum(t['status'] == 'open' for t in ts)}", "amber", True) + pill(f"전체 {len(ts)}", "gray"))
    if not ts:
        empty_state("headset", "대기 중인 상담이 없어요", "고객이 챗에서 '상담원 연결'을 요청하면 여기에 쌓입니다.")
    for t in ts[:20]:
        with st.container(key=f"tk-{t['id']}"):
            a, b = st.columns([1.6, 1], gap="medium")
            with a:
                bubbles = "".join(f'<div class="tp-chatline me"><div class="tp-bubble">{esc(x["q"])}</div></div>' for x in t["transcript"])
                html(f'''<div class="flex flex-wrap items-center gap-2">{avatar(t["customer"], 32)}<b class="text-night">{esc(t["customer"])}</b>
                  {pill("대기", "amber", True) if t["status"] == "open" else pill("처리 완료", "green", True)}
                  <span class="font-mono text-[.74rem] text-sub">#{t["id"]} · {dt.datetime.fromtimestamp(t["ts"]).strftime("%m-%d %H:%M")}</span></div>
                  <div class="mt-3 space-y-1">{bubbles}</div>'''
                     + (f'<div class="mt-2 text-[.8rem] text-leaf">{icon("circle-check", "mr-1")}처리 메모: {esc(t["memo"])} — {esc(t["handled_by"])}</div>' if t["memo"] else ""))
            with b:
                reps = "".join(f'<div class="tp-row">{tcode(r["vid"], True)}<span class="text-[.82rem]">{esc(r["headline"])}</span></div>' for r in t["reports"])
                html(f'<div class="rounded-xl bg-foam px-4 py-3"><b class="text-[.84rem] text-night">{icon("file-lines", "mr-1.5 text-teal")}고객의 검증서(읽기 전용)</b>'
                     f'{reps or "<div class=tp-muted>발행된 검증서 없음</div>"}</div>')
                if t["status"] == "open":
                    memo = st.text_input("처리 메모", key=f"tm_{t['id']}", placeholder="예: 담당 컨설턴트와 일정 조정 안내")
                    if st.button("처리 완료", key=f"tc_{t['id']}", type="primary", width="stretch", icon=":material/task_alt:"):
                        api("POST", f"/tickets/{t['id']}/close", json={"memo": memo})
                        ss.flash = f"상담 티켓 #{t['id']} 처리 완료"
                        st.rerun()


# ======================================================================= 운영 콘솔
def page_ops() -> None:
    page_head("OPERATIONS", "운영 콘솔", "실행 · Gateway · A2A 제휴사 · 거래 saga · 비용 · 품질 · Lake 를 한곳에서 봅니다. 장애 주입·전환은 step-up(ops:admin) 후에만 가능합니다.")
    ss.setdefault("ops_tab", OPS_TABS[0])
    with st.container(key="ops-tabs"):
        tab = st.segmented_control("운영 화면", OPS_TABS, key="ops_tab", label_visibility="collapsed") or OPS_TABS[0]
    {"대시보드": ops_dashboard, "Gateway · 보안": ops_gateway, "A2A 제휴사": ops_a2a, "거래 · saga": ops_commerce, "비용": ops_costs,
     "품질 · Release Gate": ops_quality, "Lake · 관계 그래프": ops_lake}[tab]()


def need_stepup(r) -> bool:
    if r.status_code == 403:
        ss.need_stepup = True
        return True
    return False


def stepup_box() -> None:
    if ss.need_stepup:
        html(f'<div class="rounded-xl bg-rose-soft px-4 py-2.5 text-[.84rem] text-rose">{icon("ban", "mr-1.5")}403 insufficient_scope — 장애 주입·전환은 '
             '로그인 때 받지 않은 ops:admin 권한이 필요합니다</div>')
        stepup_form("ops:admin", "ops")


def stepup_form(scope: str, key: str) -> None:
    """권한 상승은 비밀번호를 다시 입력받는다(Day016) — 로그인해 둔 화면을 다른 사람이 쓰더라도 민감 권한은 받지 못하게."""
    with st.form(f"stepup_{key}"):
        pw = st.text_input(f"비밀번호 다시 입력 — {scope} 권한 상승(10분 유효)", type="password",
                           placeholder=f"직접 입력 — 시연 비밀번호 {DEMO_PASSWORD}" if DEMO else "")
        if st.form_submit_button(f"권한 상승 ({scope})", type="primary", icon=":material/key:") and step_up(pw):
            st.rerun()


def ops_dashboard() -> None:
    o = get("/ops/overview")
    if not o:
        st.warning("운영 지표를 볼 권한이 없습니다")
        return
    gate = ((get("/ops/quality", {}) or {}).get("report") or {}).get("release", {})
    bs = o["by_status"]
    html(f'''<div class="flex flex-wrap items-center gap-2 text-[.82rem] text-sub">{icon("calendar-day", "text-teal")}{kdate(o["today"])} · 검증 작업자 {esc(o["worker"])}
      · 밤사이 요청 처리 {esc(o["last_jobs"] or "없음")} {pill(f"Release Gate {'통과' if gate.get('release') else '확인 필요'}", "green" if gate.get("release") else "red", True)}</div>''')
    html(kpis([kpi("오늘 검증", str(o["runs"]), " · ".join(f"{k} {v}" for k, v in o["by_verdict"].items()) or "-", True),
               kpi("서명 대기", str(bs.get("컨설턴트 서명 대기", 0) + bs.get("품질감사 대기", 0)), f"품질감사 {bs.get('품질감사 대기', 0)}"),
               kpi("생성 p95", f"{o['p95_ms'] / 1000:.1f}초", f"p50 {o['p50_ms'] / 1000:.1f}초"),
               kpi("건당 비용", f"${o['cost']['per_verdict_usd']:.4f}", f"예산 ${o['cost']['budget_per_verdict']}"),
               kpi("Gateway 호출", f"{o['gateway']['calls']:,}", f"거부 {o['gateway']['denied']} · 보안 이벤트 {o['gateway']['security_events']}"),
               kpi("예약", str(o["commerce"]["contracts"]), f"발행 {o['commerce']['published']} · 환불 {o['commerce']['refunds']}")]))
    if st.button("밤사이 검증 요청 지금 처리", key="run_jobs", type="primary", icon=":material/play_circle:"):
        with st.spinner("접수된 요청을 병렬로 검증하는 중…"):
            r = api("POST", "/jobs/requests")
        n = len(r.json().get("results", [])) if r.status_code == 200 else -1
        ss.flash = (f"새로 처리 {n}건" if n > 0 else "오늘 접수 요청은 이미 모두 처리했습니다(멱등)") if n >= 0 else f"실패 {r.status_code}"
        st.rerun()
    with st.expander("데모 상태 초기화", icon=":material/delete_forever:"):
        html("<div class='text-sub text-[.8rem] mb-2'>시연용 초기화 — 진행 중·완료된 검증을 <b>보관</b> 처리하고, 결제된 예약금은 <b>전액 환불</b>·잡아 둔 좌석은 해제합니다. "
             "원장 기록은 지우지 않습니다. 주입된 장애를 해제한 뒤 밤사이 요청을 다시 처리해 시연을 처음 상태로 되돌립니다.</div>")
        ack = st.checkbox("진행 중인 검증을 보관하고 예약금을 환불하는 것을 확인했습니다", key=f"reset_ack_{ss.get('reset_n', 0)}")
        if st.button("지금 초기화", key="demo_reset", icon=":material/delete_forever:", disabled=not ack):
            r = api("POST", "/ops/demo/reset")
            if not need_stepup(r):
                if r.status_code == 200:
                    a = r.json().get("archived", {})
                    n = len(r.json().get("jobs", []))
                    ss.flash = (f"검증 {a.get('archived', 0)}건 보관 · 환불 {a.get('refunded', 0)}건({a.get('refunded_won', 0):,}원) — "
                                f"밤사이 요청 {n}건을 다시 처리했습니다")
                    ss["reset_n"] = ss.get("reset_n", 0) + 1  # 새 키의 체크박스 — 확인 표시를 다시 요구
                else:
                    ss.flash = f"초기화 실패 {r.status_code}"
                st.rerun()
    a, b = st.columns([1.5, 1], gap="medium")
    with a:
        html(card("최근 검증", table(["실행", "패키지", "고객", "검증", "상태", "재작성", "소요"], [
            [f"<span class='font-mono text-[.74rem]'>{esc(r['run_id'])}</span>", tcode(r["vid"], True), esc(r["customer"]), verdict_pill(r["verdict"], r["score"]),
             pill(r["status_label"], STATUS_TONE.get(r["status"], "gray")), str(r["revisions"]), f"{r['ms'] / 1000:.1f}초"] for r in o["recent"]]), "list"))
    with b:
        fb = o["feedback"]
        pos = "-" if fb["positive"] is None else f"{fb['positive'] * 100:.0f}%"
        rows = [[PARTNER_KO.get(k, k), f"{pill(BREAKER_KO.get(x['breaker'], x['breaker']), 'green' if x['breaker'] == 'closed' else 'red')} 호출 {x['calls']} · 실패 {x['failures']}"]
                for k, x in o["a2a"].items()]
        ps = o.get("persistence", {})
        pg = ps.get("postgres", {})
        cache_db = ps.get("cache", {})
        graph_db = ps.get("graph", {})
        pg_parts = [pg.get("ledger"), pg.get("commerce"), pg.get("checkpoint")]
        pg_on = [x in ("postgres", "PostgresSaver") for x in pg_parts]
        pg_label = "Neon 연결" if all(pg_on) else "일부 연결" if any(pg_on) else "로컬 SQLite/JSONL"
        pg_tone = "green" if all(pg_on) else "amber" if pg.get("configured") else "gray"
        pg_detail = (f"<br><span class='text-sub'>원장 {esc(pg.get('ledger', 'sqlite'))} · commerce {esc(pg.get('commerce', 'jsonl'))} "
                     f"· 체크포인트 {esc(pg.get('checkpoint', 'SqliteSaver'))}</span>")
        db_rows = [["PostgreSQL", pill(pg_label, pg_tone) + pg_detail],
                   ["Redis 챗 캐시", pill("Upstash 연결" if cache_db.get("backend") == "redis" else "메모리", "green" if cache_db.get("backend") == "redis" else "gray")
                    + (pill("대체 모드", "amber") if cache_db.get("degraded") else "")],
                   ["Neo4j 그래프", pill("Neo4j 연결" if graph_db.get("backend") == "neo4j" else "인메모리", "green" if graph_db.get("backend") == "neo4j" else "gray")
                    + (pill("대체 모드", "amber") if graph_db.get("degraded") else "")]]
        rows = db_rows + rows + [["OTel 스팬", f"<b>{o['otel']['spans']}</b> (GenAI {o['otel']['genai_spans']})"],
                                 ["문의 챗 캐시 적중", f"<b>{o['cache']['hit_rate'] * 100:.0f}%</b>"],
                                 ["상담 연결 대기", f"<b>{o['tickets']}</b>건"], ["고객 피드백", f"<b>{fb['count']}</b>건 · 긍정 {pos}"],
                                 ["오늘 비용", f"<b>${o['cost']['total_usd']:.4f}</b> / 예산 ${o['cost']['budget_daily']}"]]
        html(card("운영 신호", table(["항목", "값"], rows), "signal"))


def ops_gateway() -> None:
    g = get("/ops/gateway")
    if not g:
        return
    html('<p class="text-[.86rem] text-sub">모든 에이전트 Tool 호출의 단일 관문. 토큰·scope·관계·승인 토큰·한도·출력 정화·서버 지문(Attestation)을 한곳에서 검사합니다.</p>')
    html(card(f"Tool 레지스트리 — MCP {len({t['tool'].split('.')[0] for t in g['registry']})}종 · Tool {len(g['registry'])}개", table(
        ["Tool", "scope", "위험", "승인 정책", "외부 데이터", "상태", "설명"],
        [[f"<code>{esc(t['tool'])}</code>", esc(t["scopes"]), pill(f"{t['risk']} {t['score']}", {"high": "red", "medium": "amber"}.get(t["risk"], "green")),
          esc(t["approval"]), "정화" if t["open_world"] else "-", pill("활성", "green") if t["enabled"] else pill("비활성", "red"),
          f"<span class='text-sub'>{esc(t['description'][:64])}</span>"] for t in g["registry"]]), "toolbox"))
    a, b = st.columns(2, gap="medium")
    with a:
        html(card("서버 지문 (Attestation)", table(["서버", "승인 지문", "현재", "판정"], [
            [esc(s), f"<code>{esc(v['approved'])}</code>", f"<code>{esc(v['current'])}</code>", pill(v["status"], "green" if v["status"] == "trusted" else "red")]
            for s, v in g["attestation"].items()]), "fingerprint"))
    with b:
        html(card("마켓플레이스 Tool 심사 (Poisoning 스캔)", table(["Tool", "점수", "판정", "규칙"], [
            [f"<code>{esc(m['name'])}</code>", str(m["score"]), pill(m["decision"], "red" if m["decision"] == "격리" else "green"),
             f"<span class='text-sub'>{esc(', '.join(m['rules']))}</span>"] for m in g["marketplace"]]), "store-slash"))
    html(card("보안 이벤트", table(["시각", "종류", "Tool", "주체", "실행", "내용"], [
        [esc(e["ts"]), pill(e["kind"], "amber"), f"<code>{esc(e['tool'])}</code>", esc(e["user"]), esc(e["run_id"]),
         f"<span class='text-sub'>{esc(', '.join(map(str, e['detail'])))}</span>"] for e in g["security_events"][:20]], "보안 이벤트 없음"), "triangle-exclamation"))
    html(audit_table(g["audit"][:40]))


def ops_a2a() -> None:
    a = get("/ops/a2a")
    if not a:
        return
    html('<p class="text-[.86rem] text-sub">다른 회사의 에이전트 2곳과 Agent2Agent 로 협업합니다. 회사마다 사전 등록한 공개키로 서명 카드를 검증하고, 고객이 동의한 계약 항목만 보냅니다.</p>')
    ss.a2a_mode = a["mode"]         # 위젯은 항상 서버의 현재 방식을 보여 준다(403 으로 거부되면 원래 값으로 돌아간다)
    with st.container(key="card-a2amode", horizontal=True, vertical_alignment="center"):
        html(f'<b class="text-[.86rem] text-night">{icon("tower-broadcast", "mr-1.5 text-teal")}전달 방식</b>', width="content")
        st.segmented_control("전달 방식", ["stream", "poll", "webhook"], key="a2a_mode", label_visibility="collapsed", on_change=set_a2a_mode,
                             format_func=lambda m: {"stream": "스트리밍(SSE)", "poll": "폴링", "webhook": "웹훅(HMAC)"}[m])
    stepup_box()
    for col, (pid, p) in zip(st.columns(2, gap="medium"), a["partners"].items()):
        tr, c = p["trust"], p["card"]
        with col, st.container(key=f"card-partner-{pid}"):
            head = (f"{pill('서명 검증 통과', 'green', True)} <b class='text-night'>{esc(c['provider'])}</b> <span class='text-[.78rem] text-sub'>{esc(c['name'])} "
                    f"v{esc(c['version'])} · A2A {esc(c['protocol'])}</span>" if c
                    else f"{pill('협업 거부', 'red', True)} <b class='text-night'>{esc(tr['partner'])}</b><div class='tp-code-block'>{esc(p['error'])}</div>")
            info = [("계약", f"{esc(tr['contract'])} · 등록 {esc(tr['onboarded'])}"), ("스킬", f"{esc(', '.join(tr['allowed_skills']))} ({esc(tr['purpose'])})"),
                    ("필요한 동의", esc(tr["consent"])), ("보내는 항목", esc(tr["data_shared"]))]
            info += [("서명 키", f"<code>{esc(c['kid'])}</code> · 카드 {esc(c['hash'])}")] if c else []
            bs = p["breaker"]
            breaker = "".join(f"<span class='{'on ' + s if s == bs else ''}'>{lb}</span>" for s, lb in (("closed", "정상(닫힘)"), ("half_open", "시험(반열림)"), ("open", "차단(열림)")))
            html(f'<div>{head}</div><ul class="mt-2">' + "".join(f'<li class="tp-row"><span class="w-24 flex-none text-sub">{k}</span><span>{v}</span></li>' for k, v in info)
                 + f'</ul><div class="tp-breaker">{breaker}</div><div class="text-[.76rem] text-sub">연속 실패 {p["failures"]}회 · 3회면 60초 차단</div>')
            with st.container(horizontal=True, vertical_alignment="bottom"):
                fault = st.selectbox("장애 주입(시연)", ["none", "slow", "error503", "tampered_card", "bad_card"], key=f"fault_{pid}",
                                     format_func=lambda m: {"none": "정상", "slow": "지연", "error503": "503 장애", "tampered_card": "카드 변조(받는 데이터 확대)",
                                                            "bad_card": "서명 없는 카드"}[m])
                if st.button("적용 (ops:admin)", key=f"apply_{pid}", type="primary"):
                    if not need_stepup(api("POST", "/ops/a2a/fault", json={"partner": pid, "mode": fault})):
                        ss.flash = f"{tr['partner']} 장애 주입: {fault}"
                    st.rerun()
                if st.button("서킷 초기화", key=f"reset_{pid}", icon=":material/restart_alt:"):
                    need_stepup(api("POST", "/ops/a2a/reset"))
                    st.rerun()
            html(table(["시각", "방식", "결과", "시도", "보낸 항목", "버린 항목"], [
                [esc(x["ts"]), esc(x["mode"]), pill(x["status"], "green" if x["status"] == "completed" else "red"), str(x["attempts"]),
                 f"<span class='text-sub'>{esc(', '.join(x['sent_fields']))}</span>", f"<span class='text-sub'>{esc(', '.join(x['dropped_fields']) or '-')}</span>"]
                for x in p["calls"][:6]], "위임 기록 없음"))


def set_a2a_mode() -> None:
    mode = ss.a2a_mode
    if mode and not need_stepup(api("POST", "/ops/a2a/mode", json={"mode": mode})):
        ss.flash = f"A2A 전달 방식: {mode}"


def ops_commerce() -> None:
    c = get("/ops/commerce")
    if not c:
        return
    html('<p class="text-[.86rem] text-sub">검증서 발행(되돌릴 수 없음)과 예약 saga(좌석 잡아 두기 → 예약금 결제 → 예약 확정서, 실패 시 역순 보상)를 봅니다.</p>')
    html(kpis([kpi("발행 검증서", str(len(c["published"])), "컨설턴트 서명 후에만", True), kpi("예약", str(len(c["contracts"]))),
               kpi("결제", str(len(c["payments"])), f"환불 {len(c['refunds'])}"), kpi("잡아 둔 좌석", str(sum(1 for h in c["holds"] if not h.get("released")))),
               kpi("장애 주입", esc(c["faults"]["mode"]), "가격 변경 " + (", ".join(c["price_override"]) or "없음"))]))
    a, b = st.columns([1.4, 1], gap="medium")
    with a:
        html(card("예약 기록", table(["실행", "패키지", "결과", "단계"], [
            [f"<span class='font-mono text-[.74rem]'>{esc(d['run_id'])}</span>", tcode(d["vid"], True), pill(d["status"], "green" if d["status"] == "reserved" else "red"),
             f"<span class='text-sub'>{esc(' → '.join(('✓' if s['ok'] else '×') + s['step'] for s in d['detail'].get('steps', [])))}</span>"] for d in c["deals"][:20]],
            "예약 기록 없음"), "ticket"))
    with b, st.container(key="card-saga"):
        html(f'<h3 class="font-extrabold text-night">{icon("bolt", "mr-1.5 text-rose")}saga 장애 주입(시연)</h3>'
             '<p class="mt-1 text-[.8rem] text-sub">예약 시스템 실패 → 결제·잡아 두기 자동 보상 / 검증 뒤 공급사가 가격 인상 → 거래 승인 무효</p>')
        mode = st.selectbox("장애", ["none", "contract_fail", "price_change"], key="cfault",
                            format_func=lambda m: {"none": "정상", "contract_fail": "예약 시스템 실패", "price_change": "판매가 인상"}[m])
        vid = st.text_input("가격을 바꿀 패키지", value="TP-1013", key="cfault_vid") if mode == "price_change" else ""
        if st.button("적용 (ops:admin)", key="cfault_apply", type="primary"):
            if not need_stepup(api("POST", "/ops/commerce/fault", json={"mode": mode, "vid": vid})):
                ss.flash = f"거래 장애 주입: {mode} {vid}"
            st.rerun()
        stepup_box()


def ops_costs() -> None:
    c = get("/ops/costs")
    if not c:
        return
    html('<p class="text-[.86rem] text-sub">모든 LLM 호출을 실행·고객·에이전트·모델 등급별로 기록합니다. 모의 모드라 실제 청구는 0이며 \'실제 모델 단가로 쳤을 때\' 값을 보여 줍니다.</p>')
    html(kpis([kpi("총비용", f"${c['total_usd']:.4f}", f"검증 {c['runs']}건", True), kpi("건당", f"${c['per_verdict_usd']:.4f}", f"예산 ${c['budget_per_verdict']}"),
               kpi("입력 토큰", f"{c['tokens_in']:,}"), kpi("출력 토큰", f"{c['tokens_out']:,}"), kpi("Batch API 절감", f"${c['batch_saving_usd']:.4f}", "50% 할인 가정"),
               kpi("캐싱 절감", f"${c['cache_saving_usd']:.4f}", "공통 접두부 60%")]))
    for col, (title, key, ic) in zip(st.columns(3, gap="medium"), (("에이전트별", "by_agent", "robot"), ("모델 등급별", "by_model", "layer-group"), ("고객별", "by_customer", "users"))):
        with col:
            html(card(title, hbars(c[key]), ic))


def ops_quality() -> None:
    r = ((get("/ops/quality", {}) or {}).get("report"))
    if not r:
        empty_state("clipboard-question", "eval/report.json 이 없습니다", "평가(python -m eval.run_eval)를 먼저 실행하세요.")
        return
    rel = r["release"]
    html(f'''<div class="flex flex-wrap items-center gap-2 text-[.84rem] text-sub">{pill("배포 가능" if rel["release"] else "배포 중단", "green" if rel["release"] else "red", True)}
      평가 {esc(r["generated"])} · 모델 {esc(r["model"])} · 골든셋 {r["golden"]["passed"]}/{r["golden"]["total"]}</div>''')
    html("<div class='tp-gates'>" + "".join(
        f"<div class='gate {g['result']}'><div class='t'>{icon('circle-check' if g['result'] == 'pass' else 'circle-xmark')} {esc(k)}</div>"
        f"<div class='v'>{g['value']}</div><div class='text-[.74rem] text-sub'>{esc(g['desc'])} · 기준 {g['threshold']}</div></div>"
        for k, g in rel["gates"].items()) + "</div>")
    b, c = r["verdict"], r["chat"]
    html(kpis([kpi("Step", str(b["step"]), "도구 사용 과정"), kpi("Plan", str(b["plan"]), "계획·병렬 검증"), kpi("E2E", str(b["e2e"]), "검증·조건·견적"),
               kpi("Rubric", str(b["rubric"]), "형식·표시 의무"), kpi("Ragas faithfulness", str(c["ragas"]["faithfulness"]), "문의 챗"),
               kpi("시뮬레이션", f"{r['simulation']['pass_rate'] * 100:.0f}%", f"{r['simulation']['total']}건")]))
    x, y = st.columns([1.5, 1], gap="medium")
    with x:
        html(card("검증 골든셋 — 에이전트 4종 채점", table(["ID", "시나리오", "검증", "결과", "재작성", "critic 검사"], [
            [esc(x_["id"]), esc(x_["desc"]), esc(x_["verdict"]), pill("통과", "green") if x_["pass"] else pill("실패", "red"), str(x_["revisions"]),
             f"<span class='text-sub'>{esc(', '.join(sorted(set(x_['issues']))))}</span>"] for x_ in b["cases"]]), "flask"))
    with y:
        cal = r["calibration"]
        sec = "".join(f"<div class='text-[.8rem] {'text-leaf' if ok else 'text-rose'}'>{icon('check' if ok else 'xmark', 'mr-1.5')}{esc(k)}</div>"
                      for k, ok in r["security"]["scenarios"].items())
        html(card("문의 챗 Ragas · 평가자 보정", hbars(c["ragas"], lambda v: f"{v:.3f}")
                  + f"<div class='mt-2 text-[.78rem] text-sub'>3인 라벨 Fleiss κ {cal['fleiss_kappa']} · LLM judge 위치 편향 제거 "
                  f"{cal['judge_acc_biased']} → {cal['judge_acc_debiased']}</div>"
                  f"<div class='mt-3 text-[.74rem] font-extrabold tracking-wider text-sub'>보안 (OWASP LLM Top 10)</div>{sec}", "chart-simple"))


def ops_lake() -> None:
    lk = get("/ops/lake")
    if not lk:
        return
    L, gs = lk["layers"], lk["graph"]
    html(f'<p class="text-[.86rem] text-sub">원천 → 정제 → 색인 + 그래프 · 내 열람 등급 <b class="text-night">{esc(lk["max_class"])}</b> 이하만 보입니다(원가 대장·상담 기록은 제한 등급).</p>')
    html("<div class='tp-funnel'>"
         + f"<div><small>원천(raw)</small><b>{L['raw_files']}</b><small>{esc(', '.join(f'{k} {v}' for k, v in L['by_format'].items()))}</small></div>"
         + f"<div><small>정제(clean)</small><b>{L['clean_docs']}</b><small>OCR 검토 대기 {len(L['review'])} · 마스킹 {sum(L['masked'].values())}</small></div>"
         + f"<div><small>색인 · 내 등급</small><b>{lk['chunks']}</b><small>BM25 + 해시 임베딩 · {L['ms']['index']}ms</small></div>"
         + f"<div><small>관계 그래프</small><b>{gs['nodes']}/{gs['edges']}</b><small>노드/관계 · 스키마 밖 {gs['rejected']}건 버림</small></div></div>")
    a, b = st.columns(2, gap="medium")
    with a, st.container(key="card-kg"):
        html(f'<h3 class="font-extrabold text-night">{icon("circle-nodes", "mr-1.5 text-teal")}Text2Cypher 콘솔</h3>')
        q = st.selectbox("질문", ["여행 경보 미조치 패키지 알려줘", "TP-1013 여행 경보 대상이야?", "TA-2026-007 대상 상품은?", "하나투어타임 공급 상품 알려줘"], key="kgq")
        k = api("POST", "/ops/kg", json={"question": q})
        if k.status_code == 200:
            kd = k.json()
            for res in kd["results"]:
                st.code(res["cypher"], language="cypher")
                html(table(list(res["rows"][0].keys()) if res["rows"] else ["결과"], [[esc(v) for v in row.values()] for row in res["rows"][:8]], "결과 없음"))
            st.graphviz_chart(kd["dot"], width="stretch")
    with b:
        tone = {"public": ("고객 공개", "green"), "internal": ("사내", "amber"), "restricted": ("제한", "red")}
        html(card(f"문서 {len(lk['documents'])}건", table(["문서", "분류", "종류", "청크"], [
            [f"<b>{esc(d['title'])}</b><div class='tp-muted'>{esc(d['doc_id'])} · {esc(d['source'])}</div>", pill(*tone.get(d["class"], (d["class"], "gray"))),
             esc(d["category"]), str(d["chunks"])] for d in lk["documents"]]), "folder-tree"))
        if L["review"]:
            html(card("OCR 사람 검토 대기", "".join(f"<div class='text-[.8rem] text-sub'>{esc(r['doc_id'])} {r['page']}쪽 · {esc(r['title'])} · 신뢰도 {r['confidence']}</div>"
                                                for r in L["review"]), "eye"))

