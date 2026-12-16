"""고객 앱 — 둘러보기 · 패키지 상세와 검증 받기 · 내 검증서와 예약 · 물어보기 · 내 정보."""
from __future__ import annotations

import datetime as dt
import json

import httpx
import streamlit as st

from tp_client import API, api, get, go, logout, ss
from tp_kit import (REF_RE, SHOWN, STATUS_TONE, dest, empty_state, esc, html, icon, kdate, manwon, page_head, pill, pkg_img, report, stagebar,
                    table, tcode, verdict_pill, won)
from tp_public import THEMES

CONSENT_TXT = {"loan": ("여유캐피탈 여행 할부 견적", "판매가·선수금·할부 기간·신용등급 구간"),
               "insurance": ("안심여행보험 여행자 보험 견적", "상품·테마·시즌 연도·연령대·여행 경력 구간")}
NODE_KO = {"plan": "접수·계획", "inspector": "감사 문서 판독", "historian": "경보·운영·안전 이력 대조", "appraiser": "적정가·추가비용·적합도",
           "partner": "제휴사 견적(A2A)", "judge": "검증 기준표 계산", "writer": "검증서 작성", "critic": "근거·고지 검증", "sign": "컨설턴트 서명 대기"}
IN_LINE = ("running", "pending_appraiser", "pending_audit")
SORTS = {"낮은 가격": lambda x, m: x["price"], "높은 가격": lambda x, m: -x["price"],
         "긴 일정": lambda x, m: -m.get(x["model"], {}).get("days", 0), "짧은 이동": lambda x, m: x["km"]}


def customer_view() -> None:
    me = get("/me", {}) or {}
    runs = ss.get("my_runs") or []     # 상단바가 방금 불러 둔 목록
    page = ss.page
    if page == "browse":
        listing_page(ss.vid, runs, me) if ss.vid else browse(me, runs)
    elif page == "reports":
        report_page(ss.rid, runs) if ss.rid else my_reports(runs)
    elif page == "chat":
        chat_page()
    else:
        profile_page(me)


def latest_run(runs: list[dict], vid: str) -> dict | None:
    return next((r for r in runs if r["vid"] == vid and r["status"] != "failed"), None)


def open_run(runs: list[dict], vid: str) -> dict | None:
    return next((r for r in runs if r["vid"] == vid and r.get("open")), None)


def listing_data() -> tuple[list[dict], dict]:
    data = get("/listings", {}) or {}
    return data.get("items", []), data.get("models", {})


# ======================================================================= 둘러보기
def pkg_card_html(x: dict, nights_days: str, run: dict | None, in_budget: bool, wish: bool) -> str:
    ds = dest(x["model"])
    badges = (pill("검증 가능", "green", ic="clipboard-check") if x["inspection"] else pill("감사서 미등록", "gray", ic="clipboard"))
    badges += pill("트립픽 직영", "teal") if x["certified"] else pill("제휴 공급사", "glass")
    status = ""
    if run and run["status"] in SHOWN:
        status = verdict_pill(run["verdict"], run["score"])
    elif run and run["status"] in IN_LINE:
        status = pill(run["status_label"], STATUS_TONE.get(run["status"], "gray"), True)
    extra = (pill("관심", "coral", ic="heart") if wish else "") + (pill("내 예산 이내", "sky") if in_budget else "")
    return f'''<div class="relative h-44 overflow-hidden"><img src="{pkg_img(x["model"], x["vid"], 720, 400)}" alt="{esc(x["model"])}" class="h-full w-full object-cover" loading="lazy">
        <div class="absolute inset-0 bg-gradient-to-t from-night/85 via-night/10 to-transparent"></div>
        <div class="absolute left-3 top-3 flex flex-wrap gap-1.5">{badges}</div>
        <div class="absolute bottom-3 left-4 right-4 flex items-end justify-between text-white">
          <span class="font-mono text-[.78rem] font-bold tracking-widest">{ds["dep"]} {icon("plane", "text-coral-light text-[.68rem]")} {ds["arr"]}</span>
          <span class="font-mono text-[.72rem] text-white/80">{esc(x["vid"])}</span></div></div>
      <div class="px-5 pb-3 pt-4"><div class="flex items-center justify-between text-[.72rem] font-bold text-sub">
          <span>{esc(x["segment"])} · {esc(x["fuel"])}</span><span>{esc(x["branch"])} 지점 · 등록 {kdate(x["listed_at"], False)}</span></div>
        <h3 class="mt-1.5 text-[1.05rem] font-extrabold text-night">{esc(x["model"])}</h3>
        <div class="mt-1 text-[.78rem] text-sub">{nights_days} · 총 이동 {x["km"]:,}km · 위험 판정 {esc(x["accident"])}</div>
        <div class="mt-2 flex min-h-[1.6rem] flex-wrap gap-1.5">{status}{extra}</div>
        <div class="mt-3 flex items-end justify-between border-t border-dashed border-line pt-3"><span class="text-[.72rem] text-muted">{icon("users", "mr-1")}최대 {x["seats"]}명</span>
          <span class="font-mono text-[1.3rem] font-bold text-night">{x["price"]:,}<small class="ml-1 font-sans text-[.74rem] font-semibold text-sub">만 원 / 1인</small></span></div></div>'''


def browse(me: dict, runs: list[dict]) -> None:
    items, models = listing_data()
    for k, v in (("f_seg", "전체"), ("f_trans", "전체"), ("f_budget", 500)):
        ss.setdefault(k, v)         # 위젯 기본값은 세션에만 둔다(기본값 인자와 세션 값을 함께 주면 Streamlit 이 경고한다)
    if ss.pref:                     # 랜딩 검색 카드에서 고른 조건을 한 번만 반영한다
        ss.f_seg, ss.f_trans, ss.f_budget = ss.pref.get("theme", "전체"), ss.pref.get("trans", "전체"), ss.pref.get("budget", 500)
        ss.pref = None
    mybudget = int(me.get("budget") or 0)
    page_head("EXPLORE", "여행 패키지 둘러보기", "모든 패키지는 검증을 받아 볼 수 있어요. 검증은 무료이고, 여행 검증 컨설턴트가 서명한 뒤 도착합니다.",
              pill(f"패키지 {len(items)}개", "teal", ic="suitcase-rolling") + pill(f"검증 가능 {sum(x['inspection'] for x in items)}개", "green", ic="clipboard-check")
              + (pill(f"내 예산 1인 {mybudget:,}만 원", "sky", ic="wallet") if mybudget else ""))
    with st.container(key="card-filter"):
        with st.container(key="filter-row1", horizontal=True, vertical_alignment="bottom"):
            q = st.text_input("검색", key="f_q", placeholder="여행지·테마·코드 검색 (예: 오사카, 휴양, TP-1012)", icon=":material/search:")
            seg = st.selectbox("테마", THEMES, key="f_seg")
            sort = st.selectbox("정렬", list(SORTS), key="f_sort")
        with st.container(key="filter-row2", horizontal=True, vertical_alignment="bottom"):
            trans = st.segmented_control("교통", ["전체", "항공", "기차"], key="f_trans")
            budget = st.slider("1인 최대 예산(만 원)", 50, 500, step=10, key="f_budget")
            only = st.toggle("검증 가능한 패키지만", key="f_only")
    q = (q or "").strip().lower()
    rows = [x for x in items if (seg == "전체" or x["segment"] == seg) and (not trans or trans == "전체" or x["fuel"] == trans)
            and x["price"] <= budget and (not only or x["inspection"])
            and (not q or any(q in str(v).lower() for v in (x["model"], x["segment"], x["vid"], x["branch"], dest(x["model"])["en"])))]
    rows.sort(key=lambda x: SORTS[sort](x, models))
    html(f'<div class="text-[.82rem] text-sub">{icon("filter", "mr-1.5")}<b class="text-night">{len(rows)}</b>개 패키지 · 1인 {budget:,}만 원 이하</div>')
    if not rows:
        empty_state("magnifying-glass-location", "조건에 맞는 패키지가 없습니다", "검색어를 지우거나 예산·테마 조건을 넓혀 보세요.")
        return
    wish = set(me.get("wishlist", []))
    for i in range(0, len(rows), 3):
        for col, x in zip(st.columns(3, gap="medium"), rows[i:i + 3]):
            m = models.get(x["model"], {})
            with col, st.container(key=f"pk-{x['vid']}"):
                html(pkg_card_html(x, f"{m.get('nights', '-')}박 {m.get('days', '-')}일", latest_run(runs, x["vid"]),
                                   bool(mybudget) and x["price"] <= mybudget, x["vid"] in wish))
                if st.button("자세히 보고 검증 받기" if x["inspection"] else "자세히 보기", key=f"open_{x['vid']}",
                             type="primary" if x["inspection"] else "secondary", width="stretch"):
                    go("browse", vid=x["vid"])


# ======================================================================= 패키지 상세 + 검증 받기
def listing_page(vid: str, runs: list[dict], me: dict) -> None:
    x = get(f"/listings/{vid}")
    if not x:
        empty_state("suitcase", "없는 패키지입니다", "둘러보기에서 다시 골라 주세요.")
        if st.button("둘러보기로", key="back_list0", icon=":material/arrow_back:"):
            go("browse", vid=None)
        return
    if st.button("패키지 목록", key="back_list", type="tertiary", icon=":material/arrow_back:"):
        go("browse", vid=None)
    mi, ds = x.get("model_info", {}), dest(x["model"])
    ins = x["inspection_summary"]
    html(f'''<div class="relative overflow-hidden rounded-3xl shadow-lift">
      <img src="{pkg_img(x["model"], vid, 1600, 560)}" alt="{esc(x["model"])}" class="h-[300px] w-full object-cover md:h-[340px]">
      <div class="absolute inset-0 bg-gradient-to-r from-night/95 via-night/60 to-transparent"></div>
      <div class="absolute inset-0 flex flex-col justify-end gap-3 p-6 text-white md:p-10">
        <div class="flex flex-wrap gap-1.5">{pill(vid, "glass")}{pill(x["segment"], "glass")}{pill("트립픽 직영" if x["certified"] else "제휴 공급사", "glass")}
          {pill("검증 가능", "green", ic="clipboard-check") if x["inspection"] else pill("감사서 미등록", "red", ic="clipboard")}</div>
        <div class="flex items-center gap-3 font-mono text-sm font-bold tracking-widest text-sky-soft">{ds["dep"]} <span class="h-px w-16 border-t border-dashed border-white/60"></span>
          {icon("plane", "text-coral-light")} <span class="h-px w-16 border-t border-dashed border-white/60"></span> {ds["arr"]} · {esc(ds["en"])}</div>
        <h1 class="text-[1.9rem] font-black tracking-tight text-white md:text-[2.6rem]">{esc(x["model"])} <span class="text-lg font-semibold text-sky-soft">{x["year"]}년 시즌</span></h1>
        <p class="text-sm text-[#d3e6f0]">{esc(x["seller"])} · {esc(x["branch"])} 지점 · 공급 {esc(x["maker"])}</p></div></div>''')
    left, right = st.columns([1.55, 1], gap="large")
    with left:
        spec = [("calendar-days", "여행 기간", f"{mi.get('nights', '-')}박 {mi.get('days', '-')}일"), ("route", "총 이동거리", f"{x['km']:,}km"),
                ("plane", "교통", x["fuel"]), ("umbrella-beach", "테마", x["segment"]), ("users", "최대 동행", f"{x['seats']}명"),
                ("sun", "시즌", f"{x['year']}년"), ("coins", "하루 예상 추가비용", won(mi.get("daily_misc_won", 0))), ("shield-halved", "위험 판정", x["accident"])]
        cells = "".join(f'''<div class="flex items-center gap-3"><span class="flex h-10 w-10 flex-none items-center justify-center rounded-xl bg-foam text-teal">{icon(ic)}</span>
            <div><div class="text-[.72rem] text-sub">{lb}</div><b class="text-[.9rem] text-night">{esc(v)}</b></div></div>''' for ic, lb, v in spec)
        opts = "".join(pill(o, "sky", ic="check") for o in x["options"])
        html(f'<div class="tp-card"><h3 class="font-extrabold text-night">여행 정보</h3><div class="mt-4 grid grid-cols-2 gap-4 sm:grid-cols-4">{cells}</div>'
             f'<div class="mt-5 border-t border-dashed border-line pt-4"><div class="mb-2 text-[.78rem] font-bold text-sub">포함 사항</div><div class="flex flex-wrap gap-1.5">{opts}</div></div></div>')
        rc = "".join(f'''<div class="flex items-center gap-2 rounded-xl px-3 py-2 text-[.84rem] font-semibold {"bg-leaf-soft text-leaf" if r["done"] else "bg-rose-soft text-rose"}">
            {icon("circle-check" if r["done"] else "triangle-exclamation")}{esc(r["recall"])} {esc(r["part"])} — {"조치 완료" if r["done"] else "미조치"}</div>''' for r in x["recalls"])
        rc = rc or f'<div class="rounded-xl bg-leaf-soft px-3 py-2 text-[.84rem] font-semibold text-leaf">{icon("circle-check", "mr-1.5")}여행 경보 대상 아님</div>'
        if ins["exists"]:
            note = (f'공급사 운영 감사 {kdate(ins["inspected_at"], False)} · {ins["age_days"]}일 전'
                    + (' · <b class="text-amber">유효기간 경과</b>' if ins["expired"] else "")
                    + (f' · <b class="text-amber">판독 불가 페이지 {len(ins.get("review_pages") or [])}쪽</b>' if ins.get("review_pages") else ""))
        else:
            note = '<b class="text-rose">공급사 운영 감사 보고서 미등록 — 검증할 수 없습니다</b>'
        html(f'<div class="tp-card"><h3 class="font-extrabold text-night">{icon("triangle-exclamation", "mr-1.5 text-amber")}여행 경보 · 공급사 감사</h3>'
             f'<div class="mt-3 space-y-2">{rc}</div><div class="mt-3 text-[.8rem] text-sub">{note}</div></div>')
        html(f'''<div class="tp-card !border-violet/25 !bg-violet-soft/60"><div class="flex flex-wrap items-center justify-between gap-2">
            <h3 class="font-extrabold text-night">{icon("bullhorn", "mr-1.5 text-violet")}공급사 설명</h3>{pill("공급사 주장 · 검증 전 내용", "violet")}</div>
          <p class="mt-3 text-[.9rem] leading-7 text-ink">{esc(x["description"])}</p>
          <p class="mt-2 text-[.76rem] text-sub">공급사가 직접 쓴 글입니다. 트립픽이 검증한 내용이 아니며, 검증서에서 기록과 대조합니다.</p></div>''')
    with right, st.container(key="card-book"):
        html(f'''<div class="flex items-center justify-between"><span class="tp-pill bg-night text-white">{icon("ticket")}1인 판매가</span>
            <span class="text-[.75rem] text-sub">{esc(x["seller"])}</span></div>
          <div class="mt-3 font-mono text-[2.3rem] font-bold leading-none text-night">{x["price"]:,}<span class="ml-1 font-sans text-base font-semibold text-sub">만 원</span></div>
          <p class="mt-2 text-[.8rem] text-sub">검증서 발행 후 예약금 10만 원으로 좌석을 48시간 잡아 둘 수 있어요.</p>''')
        open_r = open_run(runs, vid)
        r = open_r or latest_run(runs, vid)
        if r:
            html(f'<div class="rounded-xl bg-foam px-3 py-3"><div class="flex items-center justify-between gap-2">{pill(r["status_label"], STATUS_TONE.get(r["status"], "gray"), True)}'
                 f'<span class="font-mono text-[.7rem] text-sub">{esc(r["run_id"])}</span></div>{stagebar(r["status"], bool(r["needs_audit"]))}</div>')
            if st.button("내 검증서 보기", key="see_rep", type="primary", width="stretch", icon=":material/verified:"):
                go("reports", rid=r["run_id"], vid=None)
        if open_r:
            html(f'<div class="rounded-xl bg-sky-soft px-4 py-3 text-[.84rem] leading-6 text-sky-deep">{icon("circle-info", "mr-1.5")}'
                 '이미 이 패키지의 검증이 진행 중이거나 확인할 검증서가 있습니다. 같은 패키지는 한 번에 하나씩만 검증합니다.'
                 '<br>고객 결정을 마치거나 검증 유효기간이 지나면 다시 받을 수 있어요.</div>')
            return
        if not x["inspection"]:
            html(f'<div class="rounded-xl bg-rose-soft px-4 py-3 text-[.84rem] text-rose">{icon("circle-exclamation", "mr-1.5")}'
                 '공급사 운영 감사 보고서가 아직 등록되지 않아 검증할 수 없습니다.</div>')
            return
        html(f'''<div class="border-t border-dashed border-line pt-4"><b class="text-night">여행 계획 검증 받기</b> <span class="text-[.76rem] text-sub">무료 · 약 1분 + 컨설턴트 서명</span>
          <ul class="mt-2 space-y-1 text-[.82rem] text-ink"><li>{icon("check", "mr-2 text-leaf")}감사 문서 판독 · 경보·운영 이력 대조</li>
          <li>{icon("check", "mr-2 text-leaf")}적정가 · 추가비용 · 나에게 맞는지</li><li>{icon("check", "mr-2 text-leaf")}검증 컨설턴트 서명 후 도착(서명 전 비공개)</li></ul>
          <div class="mt-3 text-[.78rem] font-bold text-sub">비용 안내에 쓸 제휴 견적 (선택)</div></div>''')
        cons = []
        for k, (name, fields) in CONSENT_TXT.items():
            if st.checkbox(name, key=f"cons_{k}_{vid}", help=f"제공 항목: {fields} · 이름·연락처는 보내지 않아요"):
                cons.append(k)
        if st.button("검증 받기", key="ask_verdict", type="primary", width="stretch", icon=":material/fact_check:"):
            request_verdict(vid, cons)


def request_verdict(vid: str, consents: list[str]) -> None:
    """SSE 로 에이전트 노드 진행을 받아 보여 준다(Day008)."""
    status = st.status("검증 라인에 올렸습니다", expanded=True)
    done = None
    try:
        with httpx.stream("POST", f"{API}/verdicts/stream", json={"vid": vid, "consents": consents},
                          headers={"Authorization": f"Bearer {ss.token}"}, timeout=180) as r:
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
    except httpx.HTTPError as e:
        status.update(label=f"서버 연결 실패 — {e}", state="error")
    if done:
        status.update(label="검증서 작성 완료 — 여행 검증 컨설턴트 서명을 기다리고 있어요", state="complete")
        ss.flash = "검증서를 작성했습니다. 담당 컨설턴트가 서명하면 '내 검증서'에 도착합니다."
        go("reports", rid=done["run_id"], vid=None)


# ======================================================================= 내 검증서
def my_reports(runs: list[dict]) -> None:
    items, models = listing_data()
    by_vid = {x["vid"]: x for x in items}
    shown = sum(r["status"] in SHOWN for r in runs)
    page_head("MY BOARDING PASSES", "내 검증서", "서명된 검증서만 열람할 수 있어요. 검증서 유효기간은 발행일부터 7일입니다.",
              pill(f"발행 {shown}건", "green", ic="file-circle-check") + pill(f"검증 중 {sum(r['status'] in IN_LINE for r in runs)}건", "amber", ic="hourglass-half"))
    if not runs:
        empty_state("passport", "아직 검증 요청이 없어요", "둘러보기에서 마음에 드는 패키지의 '검증 받기'를 눌러 보세요.")
        if st.button("패키지 둘러보기", key="rep_browse", type="primary", icon=":material/travel_explore:"):
            go("browse")
        return
    for i in range(0, len(runs), 2):
        for col, r in zip(st.columns(2, gap="medium"), runs[i:i + 2]):
            v = by_vid.get(r["vid"], {"model": r.get("model", r["vid"]), "year": "", "price": 0})
            ds = dest(v["model"])
            pub = r["status"] in SHOWN
            with col, st.container(key=f"rc-{r['run_id']}"):
                html(f'''<div class="flex gap-4"><img src="{pkg_img(v["model"], r["vid"], 240, 240)}" alt="" class="h-24 w-24 flex-none rounded-xl object-cover">
                  <div class="min-w-0 flex-1"><div class="flex flex-wrap items-center gap-1.5">{tcode(r["vid"], True)}{pill(r["status_label"], STATUS_TONE.get(r["status"], "gray"), True)}</div>
                    <div class="mt-1.5 truncate font-extrabold text-night">{esc(v["model"])}</div>
                    <div class="font-mono text-[.74rem] text-sub">{ds["dep"]} → {ds["arr"]} · 1인 {v["price"]:,}만 원</div>
                    <div class="mt-1.5">{verdict_pill(r["verdict"], r["score"]) if pub else pill("컨설턴트 확인 중 — 검증 비공개", "gray", ic="lock")}</div></div></div>
                  {stagebar(r["status"], bool(r["needs_audit"]))}''')
                if st.button("검증서 열기" if pub else "진행 상황 보기", key=f"op_{r['run_id']}", width="stretch",
                             type="primary" if pub else "secondary"):
                    go("reports", rid=r["run_id"])


def report_page(rid: str, runs: list[dict]) -> None:
    if st.button("내 검증서", key="back_rep", type="tertiary", icon=":material/arrow_back:"):
        go("reports", rid=None)
    row = next((r for r in runs if r["run_id"] == rid), None)
    if not row:
        empty_state("file-circle-xmark", "검증서를 찾을 수 없습니다", "내 검증서 목록에서 다시 골라 주세요.")
        return
    data = get("/my/reports", {}) or {}
    rep = next((x for x in data.get("reports", []) if x["run_id"] == rid), None)
    if not rep:
        html(f'''<div class="tp-card mx-auto max-w-2xl py-10 text-center"><span class="mx-auto flex h-16 w-16 items-center justify-center rounded-full bg-amber-soft text-2xl text-amber">
            {icon("hourglass-half", "fa-spin-pulse")}</span><h3 class="mt-4 text-lg font-extrabold text-night">{tcode(row["vid"], True)} 검증서를 확인하고 있어요</h3>
          <div class="mx-auto mt-4 max-w-md">{stagebar(row["status"], bool(row["needs_audit"]))}</div>
          <p class="mt-4 text-[.88rem] leading-7 text-sub">AI 가 쓴 검증서는 담당 여행 검증 컨설턴트가 근거를 확인하고 서명해야 발행됩니다{
          " · 비추천·중대 위험·판독 불가 같은 검증은 품질감사가 한 번 더 확인합니다" if row["needs_audit"] else ""}.<br>서명 전에는 점수와 검증 결과를 보여 드리지 않아요.</p>
          <div class="mt-3 font-mono text-[.72rem] text-muted">{esc(row["run_id"])} · {esc(row["status_label"])}</div></div>''')
        if st.button("새로고침", key="rep_refresh", type="tertiary", icon=":material/refresh:"):
            st.rerun()
        return
    d = rep["report"]
    signer, auditor = rep.get("signed_name") or rep["signed_by"], rep.get("audited_name", "")
    left, right = st.columns([1.7, 1], gap="large")
    with left:
        html(report(d, d.get("refs", {}), {"signed_by": signer, "audited_by": auditor}))
    with right:
        rows = [("발행", esc(rep["published_at"][:16].replace("T", " "))), ("검증 컨설턴트", f"<b>{esc(signer)}</b>")]
        rows += [("품질감사", f"<b>{esc(auditor)}</b>")] if auditor else []
        rows += [("검증서 지문", f"<span class='font-mono text-[.74rem]'>{esc(d['report_hash'][:16])}…</span>"), ("검증 기준", "고객 공개 · 점수는 누구도 바꿀 수 없음")]
        html(f'<div class="tp-card"><h3 class="font-extrabold text-night">{icon("stamp", "mr-1.5 text-teal")}서명된 검증서</h3><ul class="mt-2">'
             + "".join(f'<li class="tp-row"><span class="w-24 flex-none text-sub">{k}</span><span class="text-night">{v}</span></li>' for k, v in rows) + "</ul></div>")
        deal_box(rid, rep, row, d, next((x for x in data.get("deals", []) if x["run_id"] == rid), None))
        with st.container(key="card-feedback", horizontal=True, vertical_alignment="center"):
            html('<span class="text-[.82rem] text-sub">이 검증서가 도움이 되었나요?</span>', width="content")
            if st.button("도움됐어요", key="fb_up", icon=":material/thumb_up:"):
                api("POST", "/feedback", json={"run_id": rid, "score": 1})
                st.toast("의견 감사합니다", icon=":material/favorite:")
            if st.button("아쉬워요", key="fb_down", icon=":material/thumb_down:"):
                api("POST", "/feedback", json={"run_id": rid, "score": 0})
                st.toast("품질감사팀에 전달했어요")


STEP_KO = {"hold_vehicle": "좌석·상품 잡아 두기", "charge_deposit": "예약금 결제", "issue_contract": "예약 확정서 발급",
           "refund_deposit": "예약금 환불(보상)", "release_hold": "잡아 두기 해제(보상)"}


def deal_box(rid: str, rep: dict, row: dict, d: dict, deal: dict | None) -> None:
    """예약 — 검증서 조건 그대로 예약 saga(잡아 두기 → 예약금 결제 → 확정서, 실패 시 역순 보상)."""
    if deal:
        dd, ok = deal["detail"], deal["status"] == "reserved"
        steps = "".join(f'<li class="flex gap-2 py-1 text-[.82rem] {"text-leaf" if s["ok"] else "text-rose"}">{icon("circle-check" if s["ok"] else "circle-xmark", "mt-1")}'
                        f'<span>{esc(STEP_KO.get(s["step"], s["step"]))}<small class="block text-sub">{esc(s["detail"])}</small></span></li>' for s in dd.get("steps", []))
        msg = (f'{esc(dd["until"].replace("T", " ")[:16])}까지 좌석을 잡아 둡니다 · 예약금 {won(dd["amount"])} · 예약 확정서 {esc(dd["contract_id"])}' if ok
               else f'{esc(dd.get("error", ""))}{" — 결제된 예약금은 자동 환불되었습니다" if dd.get("compensated") else ""}')
        html(f'''<div class="tp-ticket {"ok" if ok else "bad"}"><div class="font-mono text-[.7rem] font-bold tracking-[.2em]">{"CONFIRMED" if ok else "NOT BOOKED"}</div>
          <h3 class="mt-1 text-lg font-extrabold">{"예약 완료" if ok else "예약이 진행되지 않았어요"}</h3><p class="mt-1 text-[.84rem]">{msg}</p><ul class="mt-2">{steps}</ul></div>''')
    elif row["status"] == "declined":
        html(f'<div class="tp-card text-[.86rem] text-sub">{icon("clock-rotate-left", "mr-1.5")}예약을 미뤘습니다. 검증서는 유효기간 안에 다시 볼 수 있어요.</div>')
    elif rep["awaiting"]:
        with st.container(key="card-deal"):
            html(f'''<h3 class="font-extrabold text-night">{icon("ticket", "mr-1.5 text-coral")}예약하기</h3>
              <p class="mt-1 text-[.82rem] text-sub">검증서에 적힌 조건 그대로 예약금 10만 원으로 좌석을 48시간 잡아 둡니다.</p>
              <ul class="mt-2"><li class="tp-row"><span class="w-24 flex-none text-sub">패키지</span><span>{tcode(d["vid"], True)} {esc(d["model"])}</span></li>
                <li class="tp-row"><span class="w-24 flex-none text-sub">1인 판매가</span><b>{manwon(d["price"])}</b></li>
                <li class="tp-row"><span class="w-24 flex-none text-sub">예약금</span><b class="text-coral-dark">100,000원</b></li>
                <li class="tp-row"><span class="w-24 flex-none text-sub">묶이는 검증서</span><span class="font-mono text-[.74rem]">{esc(d["report_hash"][:12])}</span></li></ul>
              <p class="mt-2 text-[.74rem] leading-6 text-muted">결제 승인은 이 금액·패키지·판매가·검증서에만 묶인 60초짜리 승인으로 처리됩니다. 검증 뒤 판매가가 바뀌면 진행되지 않습니다.</p>''')
            agree = st.checkbox("예약 약관(예약금·48시간·환불)에 동의합니다", key=f"agree_{rid}")
            with st.container(horizontal=True):
                if st.button("예약금 결제하고 예약", key="reserve", type="primary", disabled=not agree, icon=":material/credit_card:"):
                    with st.spinner("좌석 잡아 두기 → 예약금 결제 → 예약 확정서 발급…"):
                        r = api("POST", f"/runs/{rid}/deal", json={"action": "reserve"})
                    body = r.json()
                    ss.flash = ("예약이 완료되었습니다" if r.status_code == 200 and body["status"] == "reserved" else
                                f"예약 실패 — {(body.get('deal') or {}).get('error', body.get('detail', ''))}" if r.status_code == 200
                                else f"{r.status_code} — {body.get('detail')}")
                    st.rerun()
                if st.button("나중에", key="decline"):
                    api("POST", f"/runs/{rid}/deal", json={"action": "decline"})
                    st.rerun()


# ======================================================================= 물어보기
SUGGEST = ["TP-1012 여행 경보 대상이야?", "예약금은 얼마고 환불돼?", "100만 원 이하 미식 패키지 있어?", "검증 점수는 어떻게 계산해?",
           "위험 이력은 빼고 알려줘", "상담원 연결해 주세요"]
ROUTE_TAG = {"policy": ("정책 안내", "amber"), "graph": ("관계 그래프", "sky"), "listing": ("패키지 찾기", "green"), "report": ("내 검증서", "teal"),
             "search": ("공개 문서", "gray"), "handoff": ("상담 연결", "violet")}


def ask(q: str) -> None:
    with st.spinner("근거를 찾는 중…"):
        r = api("POST", "/chat", json={"question": q})
    ss.chat += [{"role": "me", "text": q}, {"role": "bot", "ans": r.json() if r.status_code == 200 else
                 {"route": "", "kind": "refusal", "lines": [{"text": "오류가 났습니다 — 잠시 후 다시 시도하세요"}], "refs": []}}]
    st.rerun()


def chat_page() -> None:
    page_head("ASK TRIPPICK", "물어보기", "공개 문서·여행 경보 그래프·패키지 정보·내 검증서로만 답해요. 문장마다 근거 번호가 붙습니다.")
    left, right = st.columns([2.1, 1], gap="large")
    with left:
        with st.container(key="card-chat", height=540):
            if not ss.chat:
                html(f'''<div class="tp-chatline ai"><span class="tp-botav">{icon("plane-departure")}</span><div class="tp-bubble">
                  안녕하세요! 패키지·여행 경보·예약금·검증 기준, 그리고 받으신 검증서에 대해 물어보세요.<br>
                  <span class="text-[.78rem] text-sub">오른쪽 자주 묻는 질문을 눌러 바로 시작할 수 있어요.</span></div></div>''')
            for m in ss.chat:
                if m["role"] == "me":
                    html(f'<div class="tp-chatline me"><div class="tp-bubble">{esc(m["text"])}</div></div>')
                    continue
                a = m["ans"]
                tag, tone = ROUTE_TAG.get(a.get("route"), ("", "gray"))
                body = "".join(f"<div class='my-0.5'>{esc(REF_RE.sub('', ln['text']))}</div>" for ln in a.get("lines", []))
                src = "".join(pill(r, "outline") for r in a.get("refs", [])[:5])
                meta = (f"<div class='mt-1.5 text-[.74rem] text-sub'>{esc(a['note'])}</div>" if a.get("note") else "")
                meta += (f"<div class='mt-1.5 text-[.78rem] font-semibold text-violet'>{icon('headset', 'mr-1')}상담 티켓 #{a['ticket']} 접수 — 매니저가 확인합니다</div>"
                         if a.get("ticket") else "")
                html(f'''<div class="tp-chatline ai"><span class="tp-botav">{icon("plane-departure")}</span>
                  <div class="tp-bubble{' refuse' if a.get('kind') == 'refusal' else ''}"><div class="mb-1 flex flex-wrap gap-1">{pill(tag, tone) if tag else ""}
                  {pill("캐시", "gray", ic="bolt") if a.get("cached") else ""}</div>{body}{meta}{f'<div class="mt-2 flex flex-wrap gap-1">{src}</div>' if src else ""}</div></div>''')
        q = st.chat_input("궁금한 점을 물어보세요", key="chat_q")
        if ss.chat and st.button("대화 지우기", key="chat_clear", type="tertiary", icon=":material/delete_sweep:"):
            ss.chat = []
            st.rerun()
    with right:
        with st.container(key="card-suggest"):
            html(f'<h3 class="font-extrabold text-night">{icon("lightbulb", "mr-1.5 text-coral")}자주 묻는 질문</h3>')
            for i, s in enumerate(SUGGEST):
                if st.button(s, key=f"sg_{i}", width="stretch"):
                    q = s
        html(f'''<div class="tp-card"><h3 class="font-extrabold text-night">{icon("ban", "mr-1.5 text-rose")}AI 가 답하지 않는 것</h3>
          <ul class="mt-2 space-y-1.5 text-[.84rem] text-ink"><li>{icon("xmark", "mr-2 text-rose")}위험·경보 이력을 빼거나 줄여 달라는 요청</li>
          <li>{icon("xmark", "mr-2 text-rose")}앞으로의 가격·환율 전망</li><li>{icon("xmark", "mr-2 text-rose")}공급원가·마진 같은 내부 정보</li>
          <li>{icon("xmark", "mr-2 text-rose")}다른 고객의 정보</li><li>{icon("headset", "mr-2 text-violet")}가격 할인 약속 — 상담원에게 연결해 드려요</li></ul></div>''')
    if q and q.strip():
        ask(q.strip())


# ======================================================================= 내 정보
def profile_page(me: dict) -> None:
    page_head("MY PAGE", "내 정보", "검증·견적에 쓰이는 조건과, 언제 어떤 정보가 어느 회사에 제공되었는지 확인합니다.")
    chips = [("wallet", f"1인 예산 {manwon(me.get('budget'))}"), ("calendar-days", f"희망 일정 {me.get('travel_days', '-')}일"),
             ("users", f"동행 {me.get('travelers', '-')}명"), ("passport", "여권 준비됨" if me.get("passport_ready") else "여권 확인 필요"),
             ("bell", f"알림 {me.get('channel') or '-'}")]
    html(f'''<div class="tp-passcover"><div class="relative flex flex-col gap-5 md:flex-row md:items-center">
        <span class="flex h-16 w-16 flex-none items-center justify-center rounded-2xl bg-coral text-2xl font-black text-white">{esc((me.get("name") or "?")[-2:])}</span>
        <div><div class="font-mono text-[.7rem] font-bold tracking-[.25em] text-coral-light">PASSPORT · 여행자 프로필</div>
          <h2 class="mt-1 text-2xl font-extrabold text-white">{esc(me.get("name", ""))}<span class="ml-2 font-mono text-sm font-normal text-sky-soft">{esc(me.get("customer_id", ""))}</span></h2>
          <p class="mt-1 text-sm text-[#b7cfdc]">{esc(me.get("purpose", ""))}</p>
          <div class="mt-3 flex flex-wrap gap-2">{"".join(pill(t, "glass", ic=ic) for ic, t in chips)}</div></div></div></div>''')
    a, b = st.columns([1, 1.4], gap="medium")
    with a:
        rows = [("연령대·여행 경력", f"{me.get('age_band', '-')} · {me.get('travel_band', '-')}"), ("신용등급 구간", me.get("credit_band")),
                ("할부 조건", f"선수금 {manwon(me.get('down_payment'))} · {me.get('term')}개월"), ("여행 속도", me.get("pace")), ("거주 지역", me.get("region") or "-")]
        html(f'<div class="tp-card"><h3 class="font-extrabold text-night">{icon("id-card", "mr-1.5 text-teal")}검증·견적 조건</h3><ul class="mt-2">'
             + "".join(f'<li class="tp-row"><span class="w-32 flex-none text-sub">{esc(k)}</span><b class="text-night">{esc(v)}</b></li>' for k, v in rows)
             + '</ul><p class="mt-2 text-[.76rem] text-muted">연락처·이메일은 검증 에이전트에게 전달되지 않습니다(고객 프로필 Tool 이 돌려주지 않음).</p></div>')
        if ss.oauth:
            with st.expander("로그인 보안 흐름 (OAuth 2.1 + PKCE + OIDC)", icon=":material/encrypted:"):
                html("<ul>" + "".join(f'<li class="tp-row"><b class="w-24 flex-none text-night">{esc(k)}</b><span class="break-all font-mono text-[.74rem] text-sub">{esc(v)}</span></li>'
                                      for k, v in ss.oauth["steps"]) + f'</ul><div class="mt-2 text-[.74rem] text-sub">scope: {esc(ss.oauth["scope"])}</div>')
        if st.button("로그아웃", key="cust_logout", icon=":material/logout:"):
            logout()
    with b:
        sh = (get("/my/sharing", {}) or {}).get("items", [])
        html(card_html("user-shield", "개인정보 제3자 제공 내역", "검증 요청 때 동의한 견적만, 계약상 제공 항목만 보냈습니다. 값은 기록하지 않고 항목 이름만 남깁니다.",
                       table(["시각", "회사", "목적", "보낸 항목", "결과"],
                             [[dt.datetime.fromtimestamp(x["ts"]).strftime("%m-%d %H:%M"), f"<b>{esc(x['provider'])}</b>", esc(x["purpose"]),
                               f"<span class='text-sub'>{esc(', '.join(x['fields']))}</span>", pill(x["status"], "green" if x["status"] == "completed" else "red")] for x in sh],
                             "제공 내역 없음")))
        deals = (get("/my/reports", {}) or {}).get("deals", [])
        html(card_html("ticket", "예약 내역", "", table(["패키지", "결과", "내용"], [
            [tcode(x["vid"], True), pill("예약 완료" if x["status"] == "reserved" else "실패·환불", "green" if x["status"] == "reserved" else "red"),
             f"<span class='text-sub'>{esc(x['detail'].get('contract_id') or x['detail'].get('error', ''))}</span>"] for x in deals], "예약 내역 없음")))


def card_html(ic: str, title: str, desc: str, body: str) -> str:
    return (f'<div class="tp-card"><h3 class="font-extrabold text-night">{icon(ic, "mr-1.5 text-teal")}{title}</h3>'
            + (f'<p class="mt-1 text-[.78rem] text-sub">{desc}</p>' if desc else "") + f'<div class="mt-3">{body}</div></div>')
