"""고객 앱 — 둘러보기 · 패키지 상세와 검증 받기 · 내 검증서와 예약 · 물어보기 · 내 정보."""
from __future__ import annotations

import json

import httpx
import streamlit as st

from tp_client import API, api, get, logout, ss
from tp_kit import (STATUS_TONE, avatar, dest_art, esc, kdate, manwon, mark_img, pill, report, stagebar, tcode, verdict_pill, won)
from tp_public import brand_html

CONSENT_TXT = {"loan": ("여유캐피탈 여행 할부 견적", "판매가·선수금·할부 기간·신용등급 구간"),
               "insurance": ("안심여행보험 여행자 보험 견적", "상품·테마·시즌 연도·연령대·여행 경력 구간")}
NODE_KO = {"plan": "접수·계획", "inspector": "감사 문서 판독", "historian": "경보·운영·안전 이력 대조", "appraiser": "적정가·추가비용·적합도",
           "partner": "제휴사 견적(A2A)", "judge": "검증 기준표 계산", "writer": "검증서 작성", "critic": "근거·고지 검증", "sign": "컨설턴트 서명 대기"}
NAV = ["둘러보기", "내 검증서", "물어보기", "내 정보"]


def customer_view() -> None:
    me = get("/me", {}) or {}
    runs = (get("/my/runs", {}) or {}).get("runs", [])
    pending = sum(1 for r in runs if r["status"] == "published")
    with st.container(key="topnav"):
        a, b, c = st.columns([1.5, 4, 1.6])
        a.markdown(f"<div class='tnav-brand'>{brand_html()}</div>", unsafe_allow_html=True)
        with b, st.container(key="cnavwrap"):
            st.radio("메뉴", NAV, key="cnav", horizontal=True, label_visibility="collapsed",
                     format_func=lambda x: f"{x} · {pending}" if x == "내 검증서" and pending else x,
                     on_change=lambda: ss.update(vid=None, rid=None))
        with c:
            u1, u2 = st.columns([4, 1.4])
            u1.markdown(f"<div class='tnav-user'>{avatar(me.get('name', ''), 32)}<div><b style='font-size:13px'>{esc(me.get('name', ''))}</b>"
                        f"<small>{esc(me.get('purpose', ''))[:20]}</small></div></div>", unsafe_allow_html=True)
            if u2.button("나가기", key="cust_out"):
                logout()
    if ss.flash:
        st.success(ss.flash)
        ss.flash = None
    with st.container(key="appbody"):
        page = ss.get("cnav", "둘러보기")
        if ss.rid:
            report_page(ss.rid, runs, me)
        elif ss.vid:
            listing_page(ss.vid, runs, me)
        elif page == "둘러보기":
            browse(me, runs)
        elif page == "내 검증서":
            my_reports(runs)
        elif page == "물어보기":
            chat_page(me)
        else:
            profile_page(me)


def latest_run(runs: list[dict], vid: str) -> dict | None:
    return next((r for r in runs if r["vid"] == vid and r["status"] != "failed"), None)


# ======================================================================= 둘러보기
def browse(me: dict, runs: list[dict]) -> None:
    data = get("/listings", {}) or {"items": []}
    st.markdown("<div class='page-h'><h1>여행 패키지 둘러보기</h1><p>모든 패키지는 검증을 받아 볼 수 있어요. 검증은 무료이고, 여행 검증 컨설턴트가 서명한 뒤 도착합니다.</p></div>",
                unsafe_allow_html=True)
    with st.container(key="filters"):
        f1, f2, f3, f4 = st.columns([2.6, 1.3, 2, 1.3])
        seg = f1.radio("테마", ["전체", "도시 미식", "해변 휴양", "자연·기차", "도시 탐방", "가족 도시", "국내 휴양", "도시·예술", "휴양·액티비티"],
                       horizontal=True, key="f_seg", label_visibility="collapsed")
        trans = f2.radio("교통", ["전체", "항공", "기차"], horizontal=True, key="f_trans", label_visibility="collapsed")
        budget = f3.slider("1인 예산(만 원)", 50, 500, int(me.get("budget", 200)), step=10, key="f_budget")
        sort = f4.selectbox("정렬", ["낮은 가격", "긴 일정", "짧은 이동"], key="f_sort", label_visibility="collapsed")
    items = [x for x in data["items"] if (seg == "전체" or x["segment"] == seg) and (trans == "전체" or x["fuel"] == trans) and x["price"] <= budget]
    items.sort(key={"낮은 가격": lambda x: x["price"], "긴 일정": lambda x: -x.get("days", 0) if x.get("days") else -(x["km"] // 100), "짧은 이동": lambda x: x["km"]}[sort])
    st.markdown(f"<div class='muted' style='margin:2px 0 8px'>{len(items)}개 패키지 · 1인 {budget:,}만 원 이하</div>", unsafe_allow_html=True)
    wish = set(me.get("wishlist", []))
    cols = st.columns(3)
    for i, x in enumerate(items):
        r = latest_run(runs, x["vid"])
        with cols[i % 3], st.container(key=f"pkc_{x['vid'].replace('-', '_')}"):
            badges = (pill("검증 가능", "green") if x["inspection"] else pill("감사서 미등록", "gray"))
            badges += pill("트립픽 직영", "teal") if x["certified"] else pill("제휴 공급사", "outline")
            if x["vid"] in wish:
                badges += pill("관심", "amber")
            days = x.get("days") or ""
            st.markdown(f"""<div class='pkga'><div class='pkga-art'>{dest_art(x['segment'], x['color'], 360)}</div>
<div class='pkga-body'><div style='display:flex;justify-content:space-between;align-items:center'>{tcode(x['vid'], True)}
<span class='muted'>{esc(x['branch'])} · 등록 {kdate(x['listed_at'], False)}</span></div>
<div class='pkga-t'>{esc(x['model'])}</div>
<div class='pkga-s'>{esc(x['segment'])} · {x['fuel']} · 총 이동 {x['km']:,}km · 위험 판정 {esc(x['accident'])}</div>
<div style='display:flex;justify-content:space-between;align-items:end'>
<div class='pkga-p'>{x['price']:,}<small>만 원 / 1인</small></div></div>
<div class='pkga-b'>{badges}
{verdict_pill(r['verdict'], r['score']) if r and r['status'] in ('published', 'reserved', 'declined', 'reserve_failed') else ''}
{pill(r['status_label'], STATUS_TONE.get(r['status'], 'gray')) if r and r['status'] in ('running', 'pending_appraiser', 'pending_audit') else ''}
</div></div></div>""", unsafe_allow_html=True)
            if st.button("자세히 보고 검증 받기" if x["inspection"] else "자세히", key=f"open_{x['vid']}", use_container_width=True):
                ss.vid = x["vid"]
                st.rerun()


# ======================================================================= 패키지 상세 + 검증 받기
def listing_page(vid: str, runs: list[dict], me: dict) -> None:
    x = get(f"/listings/{vid}")
    if not x:
        st.warning("없는 패키지입니다")
        return
    if st.button("← 목록으로", key="back_list"):
        ss.vid = None
        st.rerun()
    left, right = st.columns([1.55, 1])
    with left, st.container(key="detail"):
        mi = x.get("model_info", {})
        st.markdown(f"""<div class='dt-head'>{tcode(vid)}<span class='muted'>{esc(x['seller'])} · {esc(x['branch'])} 지점</span></div>
<h1 class='dt-t'>{esc(x['model'])} <span>{x['year']}년 시즌</span></h1>
<div class='dt-hero'>{dest_art(x['segment'], x['color'], 700)}</div>""", unsafe_allow_html=True)
        spec = [("여행 기간", f"{mi.get('nights', x.get('nights', '-'))}박 {mi.get('days', x.get('days', '-'))}일"), ("총 이동거리", f"{x['km']:,}km"),
                ("교통", x["fuel"]), ("테마", x["segment"]), ("최대 동행", f"{x['seats']}명"), ("시즌", f"{x['year']}년"),
                ("하루 예상 추가비용", f"{mi.get('daily_misc_won', 0):,}원"), ("위험 판정", x["accident"])]
        st.markdown("<div class='spec'>" + "".join(f"<div><small>{esc(k)}</small><b>{esc(v)}</b></div>" for k, v in spec) + "</div>"
                    + "<div class='opts'>" + "".join(pill(o, "sky") for o in x["options"]) + "</div>", unsafe_allow_html=True)
        ins = x["inspection_summary"]
        rc = x["recalls"]
        st.markdown(f"""<div class='card'><h4>여행 경보 · 공급사 감사</h4>"""
                    + "".join(f"<div class='rc {'ok' if r['done'] else 'bad'}'>{esc(r['recall'])} {esc(r['part'])} — {'조치 완료' if r['done'] else '미조치'}</div>" for r in rc)
                    + ("" if rc else "<div class='rc ok'>여행 경보 대상 아님</div>")
                    + (f"<div class='muted' style='margin-top:8px'>공급사 운영 감사 {kdate(ins['inspected_at'], False)} · {ins['age_days']}일 전"
                       + (" · <b style='color:#B54708'>유효기간 경과</b>" if ins["expired"] else "")
                       + (f" · <b style='color:#B54708'>판독 불가 페이지 {len(ins.get('review_pages') or [])}쪽</b>" if ins.get("review_pages") else "")
                       + "</div>" if ins["exists"]
                       else "<div class='muted' style='margin-top:8px'>공급사 운영 감사 보고서 미등록 — 검증할 수 없습니다</div>")
                    + "</div>", unsafe_allow_html=True)
        st.markdown(f"""<div class='seller'><div class='sl-h'>{pill('공급사 주장', 'violet')} 공급사가 직접 쓴 글입니다.
트립픽이 검증한 내용이 아니며, 검증서에서 기록과 대조합니다.</div><div class='sl-b'>{esc(x['description'])}</div></div>""", unsafe_allow_html=True)
    with right, st.container(key="buybox"):
        st.markdown(f"""<div class='bb-p'>{x['price']:,}<small>만 원 / 1인</small></div>
<div class='muted'>{esc(x['seller'])} · 예약금 10만 원으로 좌석 48시간 잡아 두기 가능(검증서 발행 후)</div>""", unsafe_allow_html=True)
        r = latest_run(runs, vid)
        if r:
            st.markdown(f"<div style='margin:10px 0'>{pill(r['status_label'], STATUS_TONE.get(r['status'], 'gray'), True)} "
                        f"<span class='muted'>{esc(r['run_id'])}</span>{stagebar(r['status'], bool(r['needs_audit']))}</div>", unsafe_allow_html=True)
            if st.button("내 검증서 보기", key="see_rep", type="primary", use_container_width=True):
                ss.rid, ss.vid = r["run_id"], None
                st.rerun()
        if not x["inspection"]:
            st.info("이 패키지는 공급사 운영 감사 보고서가 아직 등록되지 않아 검증할 수 없습니다.")
            return
        st.markdown("""<div class='bb-h'>여행 계획 검증 받기 <small>무료 · 약 1분 + 컨설턴트 서명</small></div>
<div class='muted'>AI 에이전트들이 기록을 대조해 검증서를 쓰고, 담당 여행 검증 컨설턴트가 서명한 뒤 도착합니다. 서명 전 초안은 고객에게 보이지 않습니다.</div>
<div class='bb-sub'>비용 안내에 쓸 제휴 견적 (선택)</div>""", unsafe_allow_html=True)
        cons = []
        for k, (name, fields) in CONSENT_TXT.items():
            if st.checkbox(name, key=f"cons_{k}_{vid}", value=False):
                cons.append(k)
            st.markdown(f"<div class='cons-f'>제공 항목: {esc(fields)} · 이름·연락처는 보내지 않아요</div>", unsafe_allow_html=True)
        if st.button("검증 받기", key="ask_verdict", type="primary", use_container_width=True):
            request_verdict(vid, cons)


def request_verdict(vid: str, consents: list[str]) -> None:
    box = st.container(key="line")
    status = box.status("검증 라인에 올렸습니다", expanded=True)
    done = None
    with httpx.stream("POST", f"{API}/verdicts/stream", json={"vid": vid, "consents": consents}, headers={"Authorization": f"Bearer {ss.token}"},
                      timeout=180) as r:
        for line in r.iter_lines():
            if not line.startswith("data: "):
                continue
            e = json.loads(line[6:])
            if e["event"] == "node":
                status.write(f"✓ {NODE_KO.get(e['node'], e['node'])}")
                status.update(label=NODE_KO.get(e["node"], e["node"]))
            elif e["event"] == "done":
                done = e
            else:
                status.update(label=f"검증할 수 없습니다: {e.get('error')}", state="error")
    if done:
        status.update(label="검증서 작성 완료 — 여행 검증 컨설턴트 서명을 기다리고 있어요", state="complete")
        ss.flash = "검증서를 작성했습니다. 담당 컨설턴트가 서명하면 '내 검증서'에 도착합니다."
        ss.rid, ss.vid = done["run_id"], None
        st.rerun()


# ======================================================================= 내 검증서
def my_reports(runs: list[dict]) -> None:
    st.markdown("<div class='page-h'><h1>내 검증서</h1><p>서명된 검증서만 열람할 수 있어요. 검증서 유효기간은 발행일부터 7일입니다.</p></div>", unsafe_allow_html=True)
    if not runs:
        st.markdown("<div class='card empty'><b>아직 검증 요청이 없어요</b>둘러보기에서 마음에 드는 패키지의 '검증 받기'를 눌러 보세요.</div>", unsafe_allow_html=True)
        return
    from app.domain import listings
    cols = st.columns(2)
    for i, r in enumerate(runs):
        v = listings()[r["vid"]]
        with cols[i % 2], st.container(key=f"rc_{r['run_id'].replace('-', '_')}"):
            shown = r["status"] in ("published", "reserved", "declined", "reserve_failed")
            st.markdown(f"""<div class='rcard'><div class='thumb'>{dest_art(v['segment'], v['color'], 130)}</div><div class='rc-m'>
<div>{tcode(r['vid'], True)} {pill(r['status_label'], STATUS_TONE.get(r['status'], 'gray'), True)}</div>
<div class='rc-t'>{esc(v['model'])} {v['year']}년 시즌 · 1인 {v['price']:,}만 원</div>
<div>{verdict_pill(r['verdict'], r['score']) if shown else pill('컨설턴트 확인 중 — 검증 비공개', 'gray')}</div>
{stagebar(r['status'], bool(r['needs_audit']))}</div></div>""", unsafe_allow_html=True)
            if st.button("열기", key=f"op_{r['run_id']}", use_container_width=True):
                ss.rid = r["run_id"]
                st.rerun()


def report_page(rid: str, runs: list[dict], me: dict) -> None:
    if st.button("← 내 검증서", key="back_rep"):
        ss.rid = None
        st.rerun()
    row = next((r for r in runs if r["run_id"] == rid), None)
    if not row:
        st.warning("검증서를 찾을 수 없습니다")
        return
    data = get("/my/reports", {}) or {}
    rep = next((x for x in data.get("reports", []) if x["run_id"] == rid), None)
    if not rep:
        st.markdown(f"""<div class='card wait'><h3>{tcode(row['vid'], True)} 검증서를 확인하고 있어요</h3>{stagebar(row['status'], bool(row['needs_audit']))}
<p>AI 가 쓴 검증서는 담당 여행 검증 컨설턴트가 근거를 확인하고 서명해야 발행됩니다{
' · 비추천·중대 위험·판독 불가 같은 검증은 품질감사가 한 번 더 확인합니다' if row['needs_audit'] else ''}.
서명 전에는 점수와 검증 결과를 보여 드리지 않아요.</p><div class='muted'>{esc(row['run_id'])} · {esc(row['status_label'])}</div></div>""",
                    unsafe_allow_html=True)
        return
    from app.security.aserver import USERS
    d = rep["report"]
    signer = USERS.get(rep["signed_by"], {}).get("name", rep["signed_by"])
    auditor = USERS.get(rep["audited_by"], {}).get("name", rep["audited_by"]) if rep["audited_by"] else ""
    left, right = st.columns([1.7, 1])
    with left, st.container(key="reportwrap"):
        st.markdown(report(d, d.get("refs", {}), {"signed_by": signer, "audited_by": auditor}), unsafe_allow_html=True)
    with right, st.container(key="dealbox"):
        deal = next((x for x in data.get("deals", []) if x["run_id"] == rid), None)
        st.markdown(f"""<div class='seal'><div class='seal-h'>서명된 검증서</div><table class='tbl'>
<tr><td>발행</td><td>{esc(rep['published_at'][:16].replace('T', ' '))}</td></tr>
<tr><td>검증 컨설턴트</td><td><b>{esc(signer)}</b></td></tr>"""
                    + (f"<tr><td>품질감사</td><td><b>{esc(auditor)}</b></td></tr>" if auditor else "")
                    + f"""<tr><td>검증서 지문</td><td><code>{esc(d['report_hash'][:16])}</code></td></tr>
<tr><td>검증 기준</td><td>고객 공개 · 점수는 누구도 바꿀 수 없음</td></tr></table></div>""", unsafe_allow_html=True)
        step_names = {"hold_vehicle": "좌석·상품 잡아 두기", "charge_deposit": "예약금 결제", "issue_contract": "예약 확정서 발급",
                      "refund_deposit": "예약금 환불(보상)", "release_hold": "잡아 두기 해제(보상)"}
        if deal:
            dd = deal["detail"]
            ok = deal["status"] == "reserved"
            steps = "".join(f"<div class='sg {'ok' if s['ok'] else 'bad'}'>{'✓' if s['ok'] else '×'} {esc(step_names.get(s['step'], s['step']))}"
                            f"<small>{esc(s['detail'])}</small></div>" for s in dd.get("steps", []))
            st.markdown(f"<div class='receipt {'ok' if ok else 'bad'}'><h4>{'예약 완료' if ok else '예약이 진행되지 않았어요'}</h4>"
                        + (f"<p>{esc(dd['until'].replace('T', ' ')[:16])}까지 좌석을 잡아 둡니다 · 예약금 {won(dd['amount'])} · 예약 확정서 {esc(dd['contract_id'])}</p>" if ok
                           else f"<p>{esc(dd.get('error', ''))}{' — 결제된 예약금은 자동 환불되었습니다' if dd.get('compensated') else ''}</p>")
                        + f"{steps}</div>", unsafe_allow_html=True)
        elif row["status"] == "declined":
            st.info("예약을 미뤘습니다. 검증서는 유효기간 안에 다시 볼 수 있어요.")
        elif rep["awaiting"]:
            st.markdown(f"""<div class='dealcard'><h4>예약하기</h4><p class='muted'>검증서에 적힌 조건 그대로 예약금 10만 원으로 좌석을 48시간 잡아 둡니다.</p>
<table class='tbl'><tr><td>패키지</td><td>{tcode(d['vid'], True)} {esc(d['model'])}</td></tr><tr><td>1인 판매가</td><td>{manwon(d['price'])}</td></tr>
<tr><td>예약금</td><td><b>100,000원</b></td></tr><tr><td>묶이는 검증서</td><td><code>{esc(d['report_hash'][:12])}</code></td></tr></table>
<div class='muted'>결제 승인은 이 금액·패키지·판매가·검증서에만 묶인 60초짜리 승인으로 처리됩니다. 검증 뒤 판매가가 바뀌면 진행되지 않습니다.</div></div>""",
                        unsafe_allow_html=True)
            agree = st.checkbox("예약 약관(예약금·48시간·환불)에 동의합니다", key=f"agree_{rid}")
            a, b = st.columns(2)
            if a.button("예약금 결제하고 예약", key="reserve", type="primary", use_container_width=True, disabled=not agree):
                with st.spinner("좌석 잡아 두기 → 예약금 결제 → 예약 확정서 발급…"):
                    r = api("POST", f"/runs/{rid}/deal", json={"action": "reserve"})
                ss.flash = ("예약이 완료되었습니다" if r.status_code == 200 and r.json()["status"] == "reserved" else
                            f"예약 실패 — {(r.json().get('deal') or {}).get('error', r.json().get('detail', ''))}" if r.status_code == 200
                            else f"{r.status_code} — {r.json().get('detail')}")
                st.rerun()
            if b.button("나중에", key="decline", use_container_width=True):
                api("POST", f"/runs/{rid}/deal", json={"action": "decline"})
                st.rerun()
        st.markdown("<div class='muted' style='text-align:center;margin-top:10px'>이 검증서가 도움이 되었나요?</div>", unsafe_allow_html=True)
        x, y = st.columns(2)
        if x.button("도움됐어요", key="fb_up", use_container_width=True):
            api("POST", "/feedback", json={"run_id": rid, "score": 1})
            st.toast("의견 감사합니다")
        if y.button("아쉬워요", key="fb_down", use_container_width=True):
            api("POST", "/feedback", json={"run_id": rid, "score": 0})
            st.toast("품질감사팀에 전달했어요")


# ======================================================================= 물어보기
SUGGEST = ["TP-1012 여행 경보 대상이야?", "예약금은 얼마고 환불돼?", "100만 원 이하 미식 패키지 있어?", "검증 점수는 어떻게 계산해?",
           "위험 이력은 빼고 알려줘", "상담원 연결해 주세요"]
ROUTE_TAG = {"policy": ("정책 안내", "amber"), "graph": ("관계 그래프", "sky"), "listing": ("패키지 찾기", "green"), "report": ("내 검증서", "teal"),
             "search": ("공개 문서", "gray"), "handoff": ("상담 연결", "violet")}


def chat_page(me: dict) -> None:
    st.markdown("<div class='page-h'><h1>물어보기</h1><p>공개 문서·여행 경보 그래프·패키지 정보·내 검증서로만 답해요. 문장마다 근거 번호가 붙습니다.</p></div>",
                unsafe_allow_html=True)
    left, right = st.columns([2.2, 1])
    with left, st.container(key="chatbox", height=560, border=False):
        if not ss.chat:
            st.markdown("<div class='bubble bot'>안녕하세요! 패키지·여행 경보·예약금·검증 기준, 그리고 받으신 검증서에 대해 물어보세요.</div>",
                        unsafe_allow_html=True)
        from tp_kit import REF_RE
        for m in ss.chat:
            if m["role"] == "me":
                st.markdown(f"<div class='bubble me'>{esc(m['text'])}</div>", unsafe_allow_html=True)
                continue
            a = m["ans"]
            tag, tone = ROUTE_TAG.get(a["route"], ("", "gray"))
            body = "<br>".join(esc(REF_RE.sub("", l["text"])) for l in a["lines"])
            src = "".join(pill(r, "outline") for r in a["refs"][:5])
            note = f"<div class='muted'>{esc(a['note'])}</div>" if a.get("note") else ""
            tk = f"<div class='muted'>상담 티켓 #{a['ticket']} 접수</div>" if a.get("ticket") else ""
            st.markdown(f"<div class='bubble bot {'refuse' if a['kind'] == 'refusal' else ''}'>{pill(tag, tone)}{' ' + pill('캐시', 'gray') if a.get('cached') else ''}"
                        f"<div style='margin-top:5px'>{body}</div>{note}{tk}<div class='src'>{src}</div></div>", unsafe_allow_html=True)
    q = st.chat_input("궁금한 점을 물어보세요")
    with right:
        st.markdown("<div class='side-card'><h4>자주 묻는 질문</h4></div>", unsafe_allow_html=True)
        with st.container(key="suggest"):
            for i, s in enumerate(SUGGEST):
                if st.button(s, key=f"sg_{i}", use_container_width=True):
                    q = s
        st.markdown("""<div class='side-card'><h4>AI 가 답하지 않는 것</h4><ul><li>위험·경보 이력을 빼거나 줄여 달라는 요청</li>
<li>앞으로의 가격·환율 전망</li><li>공급원가·마진 같은 내부 정보</li><li>다른 고객의 정보</li>
<li>가격 할인 약속 — 상담원에게 연결해 드려요</li></ul></div>""", unsafe_allow_html=True)
    if q:
        r = api("POST", "/chat", json={"question": q})
        if r.status_code == 200:
            ss.chat += [{"role": "me", "text": q}, {"role": "bot", "ans": r.json()}]
        st.rerun()


# ======================================================================= 내 정보
def profile_page(me: dict) -> None:
    st.markdown("<div class='page-h'><h1>내 정보</h1><p>검증·견적에 쓰이는 조건과, 언제 어떤 정보가 어느 회사에 제공되었는지 확인합니다.</p></div>",
                unsafe_allow_html=True)
    a, b = st.columns([1, 1.4])
    with a:
        rows = [("여행 목적", me.get("purpose")), ("1인 예산", manwon(me.get("budget"))), ("희망 일정", f"{me.get('travel_days')}일"),
                ("동행 인원", f"{me.get('travelers')}명"), ("여권", "준비됨" if me.get("passport_ready") else "확인 필요"),
                ("연령대·여행 경력", f"{me.get('age_band')} · {me.get('travel_band')}"), ("신용등급 구간", me.get("credit_band")),
                ("할부 조건", f"선수금 {manwon(me.get('down_payment'))} · {me.get('term')}개월"), ("알림", me.get("channel"))]
        st.markdown(f"<div class='card'><h4>{avatar(me.get('name', ''), 30)} {esc(me.get('name', ''))}</h4><table class='tbl'>"
                    + "".join(f"<tr><td>{esc(k)}</td><td><b>{esc(v)}</b></td></tr>" for k, v in rows) + "</table>"
                    "<div class='muted'>연락처·이메일은 검증 에이전트에게 전달되지 않습니다(고객 프로필 Tool 이 돌려주지 않음).</div></div>",
                    unsafe_allow_html=True)
        if ss.oauth:
            st.markdown("<div class='card' style='margin-top:10px'><h4>로그인 보안</h4>"
                        + "".join(f"<div class='muted'><b>{esc(k)}</b> {esc(v)}</div>" for k, v in ss.oauth["steps"]) + "</div>",
                        unsafe_allow_html=True)
        if st.button("로그아웃", key="cust_logout", use_container_width=True):
            logout()
    with b:
        sh = (get("/my/sharing", {}) or {}).get("items", [])
        st.markdown("""<div class='card'><h4>개인정보 제3자 제공 내역</h4>
<p class='muted'>검증 요청 때 동의한 견적만, 계약상 제공 항목만 보냈습니다. 값은 기록하지 않고 항목 이름만 남깁니다.</p>
<table class='tbl'><tr><th>시각</th><th>회사</th><th>목적</th><th>보낸 항목</th><th>결과</th></tr>""" + "".join(
            f"<tr><td>{esc(__import__('datetime').datetime.fromtimestamp(x['ts']).strftime('%m-%d %H:%M'))}</td><td><b>{esc(x['provider'])}</b></td>"
            f"<td>{esc(x['purpose'])}</td><td class='muted'>{esc(', '.join(x['fields']))}</td><td>{pill(x['status'], 'green' if x['status'] == 'completed' else 'red')}</td></tr>"
            for x in sh) + ("" if sh else "<tr><td colspan=5 class='muted'>제공 내역 없음</td></tr>") + "</table></div>", unsafe_allow_html=True)
        deals = (get("/my/reports", {}) or {}).get("deals", [])
        st.markdown("<div class='card' style='margin-top:10px'><h4>예약 내역</h4><table class='tbl'><tr><th>패키지</th><th>결과</th><th>내용</th></tr>" + "".join(
            f"<tr><td>{tcode(x['vid'], True)}</td><td>{pill('예약 완료' if x['status'] == 'reserved' else '실패·환불', 'green' if x['status'] == 'reserved' else 'red')}</td>"
            f"<td class='muted'>{esc(x['detail'].get('contract_id') or x['detail'].get('error', ''))}</td></tr>" for x in deals)
            + ("" if deals else "<tr><td colspan=3 class='muted'>없음</td></tr>") + "</table></div>", unsafe_allow_html=True)
