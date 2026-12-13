"""임직원 콘솔 '검증 라인' — 여행 검증 컨설턴트 서명 · 품질감사 · 고객상담 · 운영. (Day106 HITL 화면, Day107, Day111 관측)"""
from __future__ import annotations

import datetime as dt

import streamlit as st

from tp_client import api, get, logout, ss, step_up
from tp_kit import (STATUS_TONE, avatar, checklist, esc, graph_svg, hbars, kdate, kpi, pill, ref_table, report, stagebar, tcode, timeline,
                    verdict_pill, waterfall)
from tp_public import brand_html

NAV = {"appraiser": ["검증 라인", "실행 추적"],
       "auditor": ["품질감사 큐", "검증 라인", "실행 추적", "감사 로그"],
       "counselor": ["상담 연결", "검증서 조회"],
       "ops": ["대시보드", "검증 라인", "실행 추적", "Gateway · 보안", "A2A 제휴사", "거래 · saga", "비용", "품질 · Release Gate", "Lake · 관계 그래프"]}
COLS = [("서명 대기", ("pending_appraiser", "running")), ("품질감사", ("pending_audit",)), ("발행 · 고객 결정", ("published",)),
        ("완료", ("reserved", "declined", "reserve_failed", "rejected", "failed"))]


def staff_view() -> None:
    u = ss.user
    me = get("/me", {}) or {}
    st.markdown(f"<div class='staffbar'><div class='sb-brand'>{brand_html(True)}<small style='color:#7dd3fc;font-size:10px;font-weight:800;letter-spacing:.14em'>VERIFICATION LINE</small></div>"
                f"<div class='sb-user'>{avatar(u['name'], 30)} {esc(u['name'])} · {esc(me.get('title', ''))}</div></div>", unsafe_allow_html=True)
    if ss.flash:
        st.success(ss.flash)
        ss.flash = None
    with st.container(key="staffbody"):
        nav, main = st.columns([0.16, 0.84])
        with nav, st.container(key="staffnav"):
            page = st.radio("메뉴", NAV[u["role"]], key=f"nav_{u['role']}", label_visibility="collapsed")
            br = f" · {' · '.join(me.get('branches', []))}" if me.get("branches") else ""
            st.markdown(f"<div class='muted' style='margin-top:14px'>{esc(me.get('title', ''))}{esc(br)}</div>"
                        f"<div class='muted'>scope · {esc(' '.join(s for s in me.get('scope', []) if s != 'openid'))}</div>", unsafe_allow_html=True)
            if ss.oauth:
                with st.expander("로그인 경로 · PKCE · OIDC"):
                    for k, v in ss.oauth["steps"]:
                        st.markdown(f"<div class='muted'><b>{esc(k)}</b> {esc(v)}</div>", unsafe_allow_html=True)
            if st.button("로그아웃", key="staff_logout"):
                logout()
        with main:
            {"검증 라인": page_line, "품질감사 큐": page_line, "검증서 조회": page_line, "실행 추적": page_trace, "감사 로그": page_audit,
             "상담 연결": page_tickets, "대시보드": page_dashboard, "Gateway · 보안": page_gateway, "A2A 제휴사": page_a2a, "거래 · saga": page_commerce,
             "비용": page_costs, "품질 · Release Gate": page_quality, "Lake · 관계 그래프": page_lake}[page](page)


def topbar(title: str, sub: str, right: str = "") -> None:
    st.markdown(f"<div class='page-h' style='display:flex;justify-content:space-between;align-items:end;gap:12px'>"
                f"<div><h1>{esc(title)}</h1><p>{sub}</p></div><div>{right}</div></div>", unsafe_allow_html=True)


# ======================================================================= 검증 라인 (칸반) + 검토 작업대
def page_line(page: str) -> None:
    role = ss.user["role"]
    runs = (get("/runs", {}) or {}).get("runs", [])
    cnt = {n: sum(1 for r in runs if r["status"] in sts) for n, sts in COLS}
    sub = {"appraiser": "내 지점 상품의 검증서만 보입니다. AI 가 쓴 검증서의 근거를 확인하고 서명하세요 — 서명하는 순간에만 발행 권한(60초 승인 토큰)이 생깁니다.",
           "auditor": "비추천·중대 위험·자연재해·판독 불가·감사 만료 검증은 컨설턴트 서명 뒤 품질감사가 한 번 더 확인합니다. 영업이 검증을 바꾸지 못하게 하는 독립 확인입니다.",
           "counselor": "고객 상담에 필요한 검증서를 읽기 전용으로 봅니다.", "ops": "전 지점 검증 라인 현황입니다."}[role]
    topbar({"품질감사 큐": "품질감사 2차 확인", "검증서 조회": "검증서 조회"}.get(page, "검증 라인"), sub,
           pill(f"서명 대기 {cnt['서명 대기']}", "amber", True) + " " + pill(f"품질감사 {cnt['품질감사']}", "violet", True))
    if ss.sel not in {r["run_id"] for r in runs}:
        first = next((r for r in runs if r["status"] == ("pending_audit" if page == "품질감사 큐" else "pending_appraiser")), runs[0] if runs else None)
        ss.sel = first["run_id"] if first else None
    cols = st.columns(len(COLS))
    for li, (col, (name, sts)) in enumerate(zip(cols, COLS)):
        items = [r for r in runs if r["status"] in sts]
        with col, st.container(key=f"lane_{li}"):
            st.markdown(f"<div class='lane-t'><b>{name}</b><span>{len(items)}</span></div>", unsafe_allow_html=True)
            for r in items[:8]:
                sel = r["run_id"] == ss.sel
                with st.container(key=f"{'ksel' if sel else 'k'}_{r['run_id'].replace('-', '_')}"):
                    badges = verdict_pill(r["verdict"], r["score"])
                    if r["revisions"]:
                        badges += pill(f"재작성 {r['revisions']}", "sky")
                    if r["needs_audit"]:
                        badges += pill("2차", "violet")
                    st.markdown(f"<div style='display:flex;justify-content:space-between'>{tcode(r['vid'], True)}<span class='muted'>{esc(r['branch'])}</span></div>"
                                f"<div class='kt'>{esc(r['model'])}</div><div class='km'>{esc(r['customer'])} · {esc(r['status_label'])} · {esc(r['mode'])}</div>"
                                f"<div style='margin-top:5px;display:flex;gap:4px;flex-wrap:wrap'>{badges}</div>", unsafe_allow_html=True)
                    if not sel and st.button("열기", key=f"open_{r['run_id']}", use_container_width=True):
                        ss.sel = r["run_id"]
                        st.rerun()
            if not items:
                st.markdown("<div class='muted' style='text-align:center;padding:14px'>비어 있음</div>", unsafe_allow_html=True)
    if ss.sel:
        workbench(ss.sel)


def workbench(run_id: str) -> None:
    v = get(f"/runs/{run_id}")
    if not v:
        return
    d, refs = v.get("draft"), v.get("refs", {})
    st.markdown(f"<div style='display:flex;gap:10px;align-items:center;margin:14px 0 8px'>{tcode(v['vid'])}"
                f"<b>{esc(v['listing'].get('model', ''))} {v['listing'].get('year', '')}년 시즌</b>"
                f"<span class='muted'>고객 {esc(v['customer'])} · 담당 {esc(v['appraiser_name'])} · {esc(v['run_id'])}</span></div>", unsafe_allow_html=True)
    a, b = st.columns([0.6, 0.4])
    with a, st.container(key="wb_report"):
        st.markdown("<div class='muted' style='margin-bottom:6px'>고객이 받게 될 검증서 그대로입니다(서명 전에는 고객에게 보이지 않음)</div>", unsafe_allow_html=True)
        st.markdown(report(d, refs, {}), unsafe_allow_html=True)
        with st.expander(f"근거 원장 {len(refs)}건 — 등급·출처·신뢰도"):
            st.markdown(ref_table(refs), unsafe_allow_html=True)
    with b:
        with st.container(key="panel_review"):
            st.markdown(f"<h4 style='margin:0 0 6px'>검증 패널 {pill(v['status_label'], STATUS_TONE.get(v['status'], 'gray'), True)}</h4>"
                        f"{stagebar(v['status'], bool(v['needs_audit']))}", unsafe_allow_html=True)
            st.markdown(checklist(v.get("issues", [])), unsafe_allow_html=True)
            vd = v.get("verdict") or {}
            if vd.get("second_check"):
                st.markdown(f"<div class='muted'>{pill('품질감사 2차', 'violet')} 사유: {esc(', '.join(vd['second_check']))}</div>", unsafe_allow_html=True)
            actions(v)
        with st.container(key="panel_agents"):
            qs = v.get("quotes") or {}
            chips = "".join(pill(f"{'할부' if k == 'loan' else '보험'} {q.get('status')}", "green" if q.get("status") == "completed" else "red") for k, q in qs.items())
            cost, secs = v.get("cost_usd", 0), v.get("ms", 0) / 1000
            st.markdown(f"<h4 style='margin:10px 0 6px'>에이전트 기록</h4><div style='display:flex;gap:5px;flex-wrap:wrap'>{chips or pill('견적 동의 없음', 'gray')}"
                        f"{pill('외부 데이터 포함', 'violet') if v.get('tainted') else ''}{pill(f'비용 ${cost:.4f}', 'gray')}{pill(f'{secs:.1f}초', 'gray')}</div>",
                        unsafe_allow_html=True)
            st.markdown("<div class='sec-t'>계획</div>" + "".join(f"<div class='muted'>· {esc(s)}</div>" for s in v.get("plan", [])), unsafe_allow_html=True)
            st.markdown("<div class='sec-t'>진행</div>" + timeline(v.get("history", [])), unsafe_allow_html=True)


def actions(v: dict) -> None:
    role, p = ss.user["role"], v.get("pending")
    if not p:
        st.info({"reserved": "고객이 예약을 마쳤습니다", "declined": "고객이 예약을 미뤘습니다", "rejected": "반려된 검증입니다",
                 "reserve_failed": "예약 실패 — saga 보상 완료"}.get(v["status"], v["status_label"]))
        return
    if p["stage"] == "customer":
        st.info("검증서 발행 완료 — 고객의 예약 결정을 기다리는 중입니다")
        return
    mine = (p["stage"] == "appraiser" and role == "appraiser") or (p["stage"] == "audit" and role == "auditor")
    if not mine:
        st.info("담당 검증 컨설턴트 서명 대기 중입니다" if p["stage"] == "appraiser" else "품질감사 2차 확인 대기 중입니다")
        return
    comment = st.text_area("메모(감사 로그에 남고 고객에게 보이지 않음)", key=f"cm_{v['run_id']}", height=64)
    label = "서명하고 발행" if (p["stage"] == "audit" or not v["needs_audit"]) else "서명 → 품질감사 요청"
    if st.button(label, key=f"ap_{v['run_id']}", type="primary", use_container_width=True):
        decide(v["run_id"], {"action": "approve", "comment": comment})
    if p["stage"] == "appraiser":
        a, b = st.columns(2)
        if a.button("재작성 요청", key=f"rv_{v['run_id']}", use_container_width=True):
            decide(v["run_id"], {"action": "revise", "comment": comment})
        if b.button("반려", key=f"rj_{v['run_id']}", use_container_width=True):
            decide(v["run_id"], {"action": "reject", "comment": comment or "컨설턴트 반려"})
        with st.expander("컨설턴트 의견 추가 · 문장 수정 — 수정 후 자동 재검증"):
            note = st.text_input("컨설턴트 의견(검증서 끝에 붙음)", key=f"nt_{v['run_id']}", placeholder="예: 공급사 확인 결과 대체 일정 확보됨")
            from tp_kit import REF_RE
            d = v["draft"]
            opts = {f"{k}:{i}": f"{k}:{i} · {REF_RE.sub('', l['text'])[:40]}" for k, ls in d["sections"].items() for i, l in enumerate(ls)}
            key = st.selectbox("고칠 문장(선택)", ["(없음)"] + list(opts), format_func=lambda k: opts.get(k, k), key=f"ek_{v['run_id']}")
            new = ""
            if key != "(없음)":
                s, i = key.split(":")
                new = st.text_area("새 문장(근거 번호 [ID] 를 지우면 검증에서 걸립니다)", value=d["sections"][s][int(i)]["text"], key=f"ev_{v['run_id']}_{key}", height=80)
            if st.button("반영하고 재검증", key=f"ed_{v['run_id']}"):
                edits = ({"lines": {key: new}} if key != "(없음)" else {}) | ({"note": note} if note else {})
                decide(v["run_id"], {"action": "edit", "edits": edits, "comment": comment})
    elif st.button("반려", key=f"arj_{v['run_id']}", use_container_width=True):
        decide(v["run_id"], {"action": "reject", "comment": comment or "품질감사 반려"})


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
def page_trace(page: str) -> None:
    runs = (get("/runs", {}) or {}).get("runs", [])
    topbar("실행 추적", "검증 1건 = 트레이스 1개. 노드·Tool·LLM·A2A 호출의 순서와 시간을 워터폴로 봅니다(LangSmith 스타일 · OTel 스팬으로도 내보냄).")
    if not runs:
        st.info("실행 기록이 없습니다")
        return
    g = get("/ops/graph", {}) or {}
    ids = [r["run_id"] for r in runs]
    pick = st.selectbox("실행", ids, index=ids.index(ss.sel) if ss.sel in ids else 0,
                        format_func=lambda i: next(f"{r['run_id']} · {r['vid']} {r['model']} · {r['customer']} · {r['status_label']}" for r in runs if r["run_id"] == i))
    t = (get(f"/runs/{pick}/trace", {}) or {}).get("tree", [])
    active = {r["name"].split(":", 1)[1] for r in t if r["kind"] == "node"}
    st.markdown(graph_svg(g.get("edges", []), active), unsafe_allow_html=True)
    tools = [r for r in t if r["kind"] == "tool"]
    llm = [r for r in t if r["kind"] == "llm"]
    st.markdown("<div class='kpis'>" + kpi("스팬", str(len(t))) + kpi("노드 실행", str(sum(r["kind"] == "node" for r in t)))
                + kpi("Tool 호출", str(len(tools)), f"거부 {sum(1 for r in tools if r['attrs'].get('denied'))}")
                + kpi("LLM 호출", str(len(llm)), f"토큰 {sum(r['attrs'].get('tokens_in', 0) + r['attrs'].get('tokens_out', 0) for r in llm):,}")
                + kpi("A2A", str(sum(r["kind"] == "a2a" for r in t))) + kpi("보안 이벤트", str(sum(r["kind"] == "guard" and r["name"].startswith("security") for r in t)))
                + "</div>", unsafe_allow_html=True)
    st.markdown(waterfall(t), unsafe_allow_html=True)


# ======================================================================= 감사 로그 (step-up)
def page_audit(page: str) -> None:
    topbar("감사 로그", "서명·2차 확인·고객 결정 기록, 개인정보 제3자 제공 내역, Gateway Tool 호출 감사. 로그인 때는 받지 않는 audit:read 권한이 필요합니다(step-up).")
    r = api("GET", "/audit")
    if r.status_code == 403:
        st.markdown(f"<div class='card'><h4>{pill('403 insufficient_scope', 'red')} 권한이 더 필요합니다</h4><div class='code'>WWW-Authenticate: "
                    f"{esc(r.headers.get('www-authenticate', ''))}</div></div>", unsafe_allow_html=True)
        if st.button("권한 상승 요청 (audit:read)", type="primary"):
            step_up()
        return
    a = r.json()
    st.markdown("<div class='card'><h4>결정 기록</h4><table class='tbl'><tr><th>시각</th><th>실행</th><th>패키지</th><th>단계</th><th>동작</th><th>누가</th><th>메모</th></tr>" + "".join(
        f"<tr><td>{esc(x.get('ts', ''))}</td><td>{esc(x['run_id'])}</td><td>{esc(x['vid'])}</td><td>{esc(x.get('stage', ''))}</td><td>{esc(x.get('action', ''))}</td>"
        f"<td>{esc(x.get('by', ''))}</td><td>{esc(x.get('comment', ''))}</td></tr>" for x in a["decisions"][:60]) + "</table></div>", unsafe_allow_html=True)
    st.markdown("<div class='card' style='margin-top:10px'><h4>개인정보 제3자 제공 내역(전체)</h4><table class='tbl'><tr><th>시각</th><th>실행</th><th>고객</th><th>제휴사</th>"
                "<th>목적</th><th>보낸 항목</th><th>결과</th></tr>" + "".join(
                    f"<tr><td>{dt.datetime.fromtimestamp(x['ts']).strftime('%m-%d %H:%M')}</td><td>{esc(x['run_id'])}</td><td>{esc(x['customer_id'])}</td>"
                    f"<td>{esc(x['provider'])}</td><td>{esc(x['purpose'])}</td><td class='muted'>{esc(', '.join(x['fields']))}</td><td>{esc(x['status'])}</td></tr>"
                    for x in a["sharing"][:40]) + "</table></div>", unsafe_allow_html=True)
    audit_table(a["gateway"][:60])


def audit_table(rows: list[dict]) -> None:
    st.markdown("<div class='card' style='margin-top:10px'><h4>Gateway 감사 로그</h4><table class='tbl'><tr><th>시각</th><th>주체</th><th>대리</th><th>Tool</th>"
                "<th>결정</th><th>위험</th><th>정화</th><th>ms</th></tr>" + "".join(
                    f"<tr><td>{esc(x['ts'])}</td><td>{esc(x['user'])}</td><td>{esc(x.get('actor', ''))}</td><td><code>{esc(x['tool'])}</code></td>"
                    f"<td>{pill('허용', 'green') if x['decision'] == 'allow' else pill('거부', 'red')} <span class='muted'>{esc(x.get('reason', ''))}</span></td>"
                    f"<td>{esc(x['risk'])}</td><td>{esc(','.join(x.get('sanitized', [])))}</td><td>{x['ms']}</td></tr>" for x in rows) + "</table></div>",
                unsafe_allow_html=True)


# ======================================================================= 고객상담: 상담 연결 큐
def page_tickets(page: str) -> None:
    ts = (get("/tickets", {}) or {}).get("tickets", [])
    topbar("상담 연결", "AI 챗이 '가격 협상·상담원 연결' 요청을 넘긴 대화입니다. 대화 기록과 고객의 검증서를 함께 보고 처리합니다(연락처는 마스킹되어 있음).",
           pill(f"대기 {sum(t['status'] == 'open' for t in ts)}", "amber", True))
    if not ts:
        st.markdown("<div class='card empty'><b>대기 중인 상담이 없어요</b>고객이 챗에서 '상담원 연결'을 요청하면 여기에 쌓입니다.</div>", unsafe_allow_html=True)
    for t in ts[:20]:
        with st.container(key=f"tk_{t['id']}"):
            a, b = st.columns([0.62, 0.38])
            a.markdown(f"<div class='card'><h4>{avatar(t['customer'], 28)} {esc(t['customer'])} {pill('대기' if t['status'] == 'open' else '처리 완료', 'amber' if t['status'] == 'open' else 'green')}"
                       f" <span class='muted'>#{t['id']} · {dt.datetime.fromtimestamp(t['ts']).strftime('%m-%d %H:%M')}</span></h4>"
                       + "".join(f"<div class='bubble me' style='margin:4px 0 4px auto'>{esc(x['q'])}</div>" for x in t["transcript"])
                       + (f"<div class='muted'>처리 메모: {esc(t['memo'])} · {esc(t['handled_by'])}</div>" if t["memo"] else "") + "</div>", unsafe_allow_html=True)
            with b:
                st.markdown("<div class='card'><h4>고객의 검증서</h4>" + ("".join(f"<div class='muted'>{tcode(r['vid'], True)} {esc(r['headline'])}</div>" for r in t["reports"])
                                                                        or "<div class='muted'>발행된 검증서 없음</div>") + "</div>", unsafe_allow_html=True)
                if t["status"] == "open":
                    memo = st.text_input("처리 메모", key=f"tm_{t['id']}", placeholder="예: 담당 컨설턴트와 일정 조정 안내")
                    if st.button("처리 완료", key=f"tc_{t['id']}", use_container_width=True):
                        api("POST", f"/tickets/{t['id']}/close", json={"memo": memo})
                        st.rerun()


# ======================================================================= 운영 콘솔
def page_dashboard(page: str) -> None:
    o = get("/ops/overview")
    if not o:
        st.warning("운영 지표를 볼 권한이 없습니다")
        return
    rep = (get("/ops/quality", {}) or {}).get("report", {})
    gate = rep.get("release", {})
    topbar("운영 대시보드", f"{kdate(o['today'])} · 검증 작업자 {esc(o['worker'])} · 밤사이 요청 처리 {esc(o['last_jobs'] or '없음')}",
           pill(f"Release Gate {'통과' if gate.get('release') else '확인 필요'}", "green" if gate.get("release") else "red", True))
    bs = o["by_status"]
    st.markdown("<div class='kpis'>" + kpi("오늘 검증", str(o["runs"]), " · ".join(f"{k} {v}" for k, v in o["by_verdict"].items()) or "-", True)
                + kpi("서명 대기", str(bs.get("컨설턴트 서명 대기", 0) + bs.get("품질감사 대기", 0)), f"품질감사 {bs.get('품질감사 대기', 0)}")
                + kpi("생성 p95", f"{o['p95_ms'] / 1000:.1f}초", f"p50 {o['p50_ms'] / 1000:.1f}초")
                + kpi("건당 비용", f"${o['cost']['per_verdict_usd']:.4f}", f"예산 ${o['cost']['budget_per_verdict']}")
                + kpi("Gateway 호출", f"{o['gateway']['calls']:,}", f"거부 {o['gateway']['denied']} · 보안 이벤트 {o['gateway']['security_events']}")
                + kpi("예약", str(o["commerce"]["contracts"]), f"발행 {o['commerce']['published']} · 환불 {o['commerce']['refunds']}") + "</div>", unsafe_allow_html=True)
    if st.button("밤사이 검증 요청 지금 처리", type="primary"):
        with st.spinner("접수된 요청을 병렬로 검증하는 중…"):
            r = api("POST", "/jobs/requests")
        n = len(r.json().get("results", [])) if r.status_code == 200 else -1
        ss.flash = (f"새로 처리 {n}건" if n > 0 else "오늘 접수 요청은 이미 모두 처리했습니다(멱등)") if n >= 0 else f"실패 {r.status_code}"
        st.rerun()
    a, b = st.columns([0.6, 0.4])
    with a, st.container(key="panel_recent"):
        st.markdown("<h4 style='margin:0 0 6px'>최근 검증</h4><table class='tbl'><tr><th>실행</th><th>패키지</th><th>고객</th><th>검증</th><th>상태</th><th>재작성</th><th>소요</th></tr>"
                    + "".join(f"<tr><td>{esc(r['run_id'])}</td><td>{tcode(r['vid'], True)}</td><td>{esc(r['customer'])}</td><td>{verdict_pill(r['verdict'], r['score'])}</td>"
                              f"<td>{pill(r['status_label'], STATUS_TONE.get(r['status'], 'gray'))}</td><td>{r['revisions']}</td><td>{r['ms'] / 1000:.1f}초</td></tr>"
                              for r in o["recent"]) + "</table>", unsafe_allow_html=True)
    with b, st.container(key="panel_side"):
        fb = o["feedback"]
        pos = "-" if fb["positive"] is None else f"{fb['positive'] * 100:.0f}%"
        a2 = "".join(f"<tr><td>{'여유캐피탈' if k == 'yeoyucapital' else '안심여행보험'}</td><td>{pill({'closed': '정상', 'open': '차단', 'half_open': '시험'}[x['breaker']], 'green' if x['breaker'] == 'closed' else 'red')} "
                     f"호출 {x['calls']} · 실패 {x['failures']}</td></tr>" for k, x in o["a2a"].items())
        st.markdown(f"<h4 style='margin:0 0 6px'>운영 신호</h4><table class='tbl'>{a2}<tr><td>OTel 스팬</td><td><b>{o['otel']['spans']}</b> (GenAI {o['otel']['genai_spans']})</td></tr>"
                    f"<tr><td>문의 챗 캐시 적중</td><td><b>{o['cache']['hit_rate'] * 100:.0f}%</b></td></tr><tr><td>상담 연결 대기</td><td><b>{o['tickets']}</b>건</td></tr>"
                    f"<tr><td>고객 피드백</td><td><b>{fb['count']}</b>건 · 긍정 {pos}</td></tr><tr><td>오늘 비용</td><td><b>${o['cost']['total_usd']:.4f}</b> / 예산 ${o['cost']['budget_daily']}</td></tr></table>",
                    unsafe_allow_html=True)


def page_gateway(page: str) -> None:
    g = get("/ops/gateway")
    if not g:
        return
    topbar("Gateway · 보안", "모든 에이전트 Tool 호출의 단일 관문. 토큰·scope·관계·승인 토큰·한도·출력 정화·서버 지문(Attestation)을 한곳에서 검사합니다.")
    st.markdown("<div class='card'><h4>Tool 레지스트리 — MCP 7종</h4><table class='tbl'><tr><th>Tool</th><th>scope</th><th>위험</th><th>승인 정책</th><th>외부 데이터</th><th>상태</th><th>설명</th></tr>" + "".join(
        f"<tr><td><code>{esc(t['tool'])}</code></td><td>{esc(t['scopes'])}</td><td>{pill(t['risk'] + ' ' + str(t['score']), {'high': 'red', 'medium': 'amber'}.get(t['risk'], 'green'))}</td>"
        f"<td>{esc(t['approval'])}</td><td>{'정화' if t['open_world'] else '-'}</td><td>{pill('활성', 'green') if t['enabled'] else pill('비활성', 'red')}</td>"
        f"<td class='muted'>{esc(t['description'][:64])}</td></tr>" for t in g["registry"]) + "</table></div>", unsafe_allow_html=True)
    a, b = st.columns(2)
    with a:
        st.markdown("<div class='card'><h4>서버 지문 (Attestation)</h4><table class='tbl'><tr><th>서버</th><th>승인 지문</th><th>현재</th><th>판정</th></tr>" + "".join(
            f"<tr><td>{esc(s)}</td><td><code>{esc(v['approved'])}</code></td><td><code>{esc(v['current'])}</code></td><td>{pill(v['status'], 'green' if v['status'] == 'trusted' else 'red')}</td></tr>"
            for s, v in g["attestation"].items()) + "</table></div>", unsafe_allow_html=True)
    with b:
        st.markdown("<div class='card'><h4>마켓플레이스 Tool 심사 (Poisoning 스캔)</h4><table class='tbl'><tr><th>Tool</th><th>점수</th><th>판정</th><th>규칙</th></tr>" + "".join(
            f"<tr><td><code>{esc(m['name'])}</code></td><td>{m['score']}</td><td>{pill(m['decision'], 'red' if m['decision'] == '격리' else 'green')}</td>"
            f"<td class='muted'>{esc(', '.join(m['rules']))}</td></tr>" for m in g["marketplace"]) + "</table></div>", unsafe_allow_html=True)
    st.markdown("<div class='card' style='margin-top:10px'><h4>보안 이벤트</h4><table class='tbl'><tr><th>시각</th><th>종류</th><th>Tool</th><th>주체</th><th>실행</th><th>내용</th></tr>" + "".join(
        f"<tr><td>{esc(e['ts'])}</td><td>{pill(e['kind'], 'amber')}</td><td><code>{esc(e['tool'])}</code></td><td>{esc(e['user'])}</td><td>{esc(e['run_id'])}</td>"
        f"<td class='muted'>{esc(', '.join(map(str, e['detail'])))}</td></tr>" for e in g["security_events"][:20]) + "</table></div>", unsafe_allow_html=True)
    audit_table(g["audit"][:40])


def need_stepup(r) -> bool:
    if r.status_code == 403:
        st.session_state["need_stepup"] = True
        return True
    return False


def stepup_box() -> None:
    if st.session_state.get("need_stepup"):
        st.markdown(f"<div class='muted'>{pill('403 insufficient_scope', 'red')} 장애 주입·전환은 로그인 때 받지 않은 ops:admin 권한이 필요합니다</div>", unsafe_allow_html=True)
        if st.button("권한 상승 요청 (ops:admin)", key="stepup_btn"):
            st.session_state["need_stepup"] = False
            step_up()


def page_a2a(page: str) -> None:
    a = get("/ops/a2a")
    if not a:
        return
    topbar("A2A 제휴사", "다른 회사의 에이전트 2곳과 Agent2Agent 로 협업합니다. 회사마다 사전 등록한 공개키로 서명 카드를 검증하고, 고객이 동의한 계약 항목만 보냅니다.")
    mode = st.radio("전달 방식", ["stream", "poll", "webhook"], index=["stream", "poll", "webhook"].index(a["mode"]), horizontal=True, key="a2a_mode",
                    format_func=lambda m: {"stream": "스트리밍(SSE)", "poll": "폴링", "webhook": "웹훅(HMAC)"}[m])
    if mode != a["mode"] and not need_stepup(api("POST", "/ops/a2a/mode", json={"mode": mode})):
        st.rerun()
    cols = st.columns(2)
    for col, (pid, p) in zip(cols, a["partners"].items()):
        tr, c = p["trust"], p["card"]
        with col, st.container(key=f"partner_{pid}"):
            head = (f"{pill('서명 검증 통과', 'green', True)} <b>{esc(c['provider'])}</b> <span class='muted'>{esc(c['name'])} v{esc(c['version'])} · A2A {esc(c['protocol'])}</span>"
                    if c else f"{pill('협업 거부', 'red', True)} <b>{esc(tr['partner'])}</b><div class='code'>{esc(p['error'])}</div>")
            bs = p["breaker"]
            st.markdown(f"<div style='margin-bottom:6px'>{head}</div><table class='tbl'><tr><td>계약</td><td>{esc(tr['contract'])} · 등록 {esc(tr['onboarded'])}</td></tr>"
                        f"<tr><td>스킬</td><td>{esc(', '.join(tr['allowed_skills']))} ({esc(tr['purpose'])})</td></tr><tr><td>필요한 동의</td><td>{esc(tr['consent'])}</td></tr>"
                        f"<tr><td>보내는 항목</td><td>{esc(tr['data_shared'])}</td></tr>" + (f"<tr><td>서명 키</td><td><code>{esc(c['kid'])}</code> · 카드 {esc(c['hash'])}</td></tr>" if c else "")
                        + "</table><div class='breaker'>" + "".join(f"<span class='{'on ' + s if s == bs else ''}'>{l}</span>" for s, l in
                                                                   (("closed", "정상(닫힘)"), ("half_open", "시험(반열림)"), ("open", "차단(열림)")))
                        + f"</div><div class='muted' style='margin:6px 0'>연속 실패 {p['failures']}회 · 3회면 60초 차단</div>", unsafe_allow_html=True)
            fault = st.selectbox("장애 주입(시연)", ["none", "slow", "error503", "tampered_card", "bad_card"], key=f"fault_{pid}",
                                 format_func=lambda m: {"none": "정상", "slow": "지연", "error503": "503 장애", "tampered_card": "카드 변조(받는 데이터 확대)", "bad_card": "서명 없는 카드"}[m])
            x, y = st.columns(2)
            if x.button("적용 (ops:admin)", key=f"apply_{pid}", type="primary", use_container_width=True):
                r = api("POST", "/ops/a2a/fault", json={"partner": pid, "mode": fault})
                if not need_stepup(r):
                    ss.flash = f"{tr['partner']} 장애 주입: {fault}"
                st.rerun()
            if y.button("서킷 초기화", key=f"reset_{pid}", use_container_width=True):
                need_stepup(api("POST", "/ops/a2a/reset"))
                st.rerun()
            st.markdown("<table class='tbl'><tr><th>시각</th><th>방식</th><th>결과</th><th>시도</th><th>보낸 항목</th><th>버린 항목</th></tr>" + "".join(
                f"<tr><td>{esc(x_['ts'])}</td><td>{esc(x_['mode'])}</td><td>{pill(x_['status'], 'green' if x_['status'] == 'completed' else 'red')}</td><td>{x_['attempts']}</td>"
                f"<td class='muted'>{esc(', '.join(x_['sent_fields']))}</td><td class='muted'>{esc(', '.join(x_['dropped_fields']) or '-')}</td></tr>" for x_ in p["calls"][:6])
                + "</table>", unsafe_allow_html=True)
    stepup_box()


def page_commerce(page: str) -> None:
    c = get("/ops/commerce")
    if not c:
        return
    topbar("거래 · saga", "검증서 발행(되돌릴 수 없음)과 예약 saga(좌석 잡아 두기 → 예약금 결제 → 예약 확정서, 실패 시 역순 보상)를 봅니다.")
    st.markdown("<div class='kpis'>" + kpi("발행 검증서", str(len(c["published"])), "컨설턴트 서명 후에만", True) + kpi("예약", str(len(c["contracts"])))
                + kpi("결제", str(len(c["payments"])), f"환불 {len(c['refunds'])}") + kpi("잡아 둔 좌석", str(sum(1 for h in c["holds"] if not h.get("released"))))
                + kpi("장애 주입", c["faults"]["mode"], "가격 변경 " + (", ".join(c["price_override"]) or "없음")) + "</div>", unsafe_allow_html=True)
    a, b = st.columns([0.55, 0.45])
    with a:
        st.markdown("<div class='card'><h4>예약 기록</h4><table class='tbl'><tr><th>실행</th><th>패키지</th><th>결과</th><th>단계</th></tr>" + "".join(
            f"<tr><td>{esc(d['run_id'])}</td><td>{tcode(d['vid'], True)}</td><td>{pill(d['status'], 'green' if d['status'] == 'reserved' else 'red')}</td>"
            f"<td class='muted'>{esc(' → '.join(('✓' if s['ok'] else '×') + s['step'] for s in d['detail'].get('steps', [])))}</td></tr>" for d in c["deals"][:20])
            + "</table></div>", unsafe_allow_html=True)
    with b, st.container(key="panel_cfault"):
        st.markdown("<h4 style='margin:0 0 6px'>saga 장애 주입(시연)</h4><div class='muted'>예약 시스템 실패 → 결제·잡아 두기 자동 보상 / 검증 뒤 공급사가 가격 인상 → 거래 승인 무효</div>",
                    unsafe_allow_html=True)
        mode = st.selectbox("장애", ["none", "contract_fail", "price_change"], key="cfault",
                            format_func=lambda m: {"none": "정상", "contract_fail": "예약 시스템 실패", "price_change": "판매가 인상"}[m])
        vid = st.text_input("가격을 바꿀 패키지", value="TP-1013", key="cfault_vid") if mode == "price_change" else ""
        if st.button("적용 (ops:admin)", key="cfault_apply", type="primary"):
            r = api("POST", "/ops/commerce/fault", json={"mode": mode, "vid": vid})
            if not need_stepup(r):
                ss.flash = f"거래 장애 주입: {mode} {vid}"
            st.rerun()
        stepup_box()


def page_costs(page: str) -> None:
    c = get("/ops/costs")
    if not c:
        return
    topbar("비용 · FinOps", "모든 LLM 호출을 실행·고객·에이전트·모델 등급별로 기록합니다. 모의 모드라 실제 청구는 0이며 '실제 모델 단가로 쳤을 때' 값을 보여 줍니다.")
    st.markdown("<div class='kpis'>" + kpi("총비용", f"${c['total_usd']:.4f}", f"검증 {c['runs']}건", True) + kpi("건당", f"${c['per_verdict_usd']:.4f}", f"예산 ${c['budget_per_verdict']}")
                + kpi("입력 토큰", f"{c['tokens_in']:,}") + kpi("출력 토큰", f"{c['tokens_out']:,}") + kpi("Batch API 절감", f"${c['batch_saving_usd']:.4f}", "50% 할인 가정")
                + kpi("캐싱 절감", f"${c['cache_saving_usd']:.4f}", "공통 접두부 60%") + "</div>", unsafe_allow_html=True)
    a, b, d = st.columns(3)
    for col, title, key in ((a, "에이전트별", "by_agent"), (b, "모델 등급별", "by_model"), (d, "고객별", "by_customer")):
        with col, st.container(key=f"panel_cost_{key}"):
            st.markdown(f"<h4 style='margin:0 0 6px'>{title}</h4>" + hbars(c[key]), unsafe_allow_html=True)


def page_quality(page: str) -> None:
    q = get("/ops/quality")
    r = (q or {}).get("report")
    if not r:
        st.info("eval/report.json 이 없습니다 — python -m eval.run_eval")
        return
    rel = r["release"]
    topbar("품질 · Release Gate", f"평가 {esc(r['generated'])} · 모델 {esc(r['model'])} · 골든셋 {r['golden']['passed']}/{r['golden']['total']}",
           pill("배포 가능" if rel["release"] else "배포 중단", "green" if rel["release"] else "red", True))
    st.markdown("<div class='gates'>" + "".join(
        f"<div class='gate {g['result']}'><div class='t'>{esc(k)}</div><div class='v'>{g['value']}</div><div class='muted'>{esc(g['desc'])} · 기준 {g['threshold']}</div></div>"
        for k, g in rel["gates"].items()) + "</div>", unsafe_allow_html=True)
    b, c = r["verdict"], r["chat"]
    st.markdown("<div class='kpis' style='margin-top:12px'>" + kpi("Step", str(b["step"]), "도구 사용 과정") + kpi("Plan", str(b["plan"]), "계획·병렬 검증")
                + kpi("E2E", str(b["e2e"]), "검증·조건·견적") + kpi("Rubric", str(b["rubric"]), "형식·표시 의무") + kpi("Ragas faithfulness", str(c["ragas"]["faithfulness"]), "문의 챗")
                + kpi("시뮬레이션", f"{r['simulation']['pass_rate'] * 100:.0f}%", f"{r['simulation']['total']}건") + "</div>", unsafe_allow_html=True)
    x, y = st.columns([0.6, 0.4])
    with x, st.container(key="panel_golden"):
        st.markdown("<h4 style='margin:0 0 6px'>검증 골든셋 — 에이전트 4종 채점</h4><table class='tbl'><tr><th>ID</th><th>시나리오</th><th>검증</th><th>결과</th><th>재작성</th><th>critic 검사</th></tr>"
                    + "".join(f"<tr><td>{x_['id']}</td><td>{esc(x_['desc'])}</td><td>{esc(x_['verdict'])}</td><td>{pill('통과', 'green') if x_['pass'] else pill('실패', 'red')}</td>"
                              f"<td>{x_['revisions']}</td><td class='muted'>{esc(', '.join(sorted(set(x_['issues']))))}</td></tr>" for x_ in b["cases"]) + "</table>",
                    unsafe_allow_html=True)
    with y, st.container(key="panel_ragas"):
        st.markdown("<h4 style='margin:0 0 6px'>문의 챗 Ragas · 평가자 보정</h4>" + hbars(c["ragas"], lambda v: f"{v:.3f}")
                    + f"<div class='muted' style='margin-top:8px'>3인 라벨 Fleiss κ {r['calibration']['fleiss_kappa']} · LLM judge 위치 편향 제거 "
                      f"{r['calibration']['judge_acc_biased']} → {r['calibration']['judge_acc_debiased']}</div>", unsafe_allow_html=True)
        st.markdown("<div class='sec-t'>보안 (OWASP LLM Top 10)</div>" + "".join(f"<div class='muted'>{'✓' if ok else '×'} {esc(k)}</div>"
                                                                              for k, ok in r["security"]["scenarios"].items()), unsafe_allow_html=True)


def page_lake(page: str) -> None:
    lk = get("/ops/lake")
    if not lk:
        return
    L = lk["layers"]
    topbar("Knowledge Lake · 관계 그래프", f"원천 → 정제 → 색인 + 그래프 · 내 열람 등급 <b>{esc(lk['max_class'])}</b> 이하만 보입니다(원가 대장·상담 기록은 제한 등급).")
    gs = lk["graph"]
    st.markdown("<div class='funnel'>" + f"<div><small>원천(raw)</small><b>{L['raw_files']}</b><small>{esc(', '.join(f'{k} {v}' for k, v in L['by_format'].items()))}</small></div>"
                + f"<div><small>정제(clean)</small><b>{L['clean_docs']}</b><small>OCR 검토 대기 {len(L['review'])} · 마스킹 {sum(L['masked'].values())}</small></div>"
                + f"<div><small>색인 · 내 등급</small><b>{lk['chunks']}</b><small>BM25 + 해시 임베딩 · {L['ms']['index']}ms</small></div>"
                + f"<div><small>관계 그래프</small><b>{gs['nodes']}/{gs['edges']}</b><small>노드/관계 · 스키마 밖 {gs['rejected']}건 버림</small></div></div>", unsafe_allow_html=True)
    a, b = st.columns([0.5, 0.5])
    with a, st.container(key="panel_kg"):
        st.markdown("<h4 style='margin:0 0 6px'>Text2Cypher 콘솔</h4>", unsafe_allow_html=True)
        q = st.selectbox("질문", ["여행 경보 미조치 패키지 알려줘", "TP-1013 여행 경보 대상이야?", "TA-2026-007 대상 상품은?", "하나투어타임 공급 상품 알려줘"], key="kgq")
        k = api("POST", "/ops/kg", json={"question": q})
        if k.status_code == 200:
            kd = k.json()
            for res in kd["results"]:
                st.code(res["cypher"], language="cypher")
                st.markdown("<table class='tbl'>" + "".join("<tr>" + "".join(f"<td>{esc(v)}</td>" for v in row.values()) + "</tr>" for row in res["rows"][:8]) + "</table>",
                            unsafe_allow_html=True)
            st.graphviz_chart(kd["dot"], use_container_width=True)
    with b:
        st.markdown("<div class='card'><h4>문서</h4><table class='tbl'><tr><th>문서</th><th>분류</th><th>종류</th><th>청크</th></tr>" + "".join(
            f"<tr><td><b>{esc(d['title'])}</b><div class='muted'>{esc(d['doc_id'])} · {esc(d['source'])}</div></td>"
            f"<td>{pill({'public': '고객 공개', 'internal': '사내', 'restricted': '제한'}[d['class']], {'public': 'green', 'internal': 'amber', 'restricted': 'red'}[d['class']])}</td>"
            f"<td>{esc(d['category'])}</td><td>{d['chunks']}</td></tr>" for d in lk["documents"]) + "</table></div>", unsafe_allow_html=True)
        if L["review"]:
            st.markdown("<div class='card' style='margin-top:10px'><h4>OCR 사람 검토 대기</h4>" + "".join(
                f"<div class='muted'>{esc(r['doc_id'])} {r['page']}쪽 · {esc(r['title'])} · 신뢰도 {r['confidence']}</div>" for r in L["review"]) + "</div>",
                unsafe_allow_html=True)
