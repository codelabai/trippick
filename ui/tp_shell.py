"""전 페이지 공통 셸 — 상단바(로고·메뉴·사용자)·플래시·푸터.

상단바는 st.container(key="tp-topbar", horizontal=True) 하나에 로고·메뉴·버튼을 같은 줄로 넣는다.
예전처럼 HTML 헤더 위에 음수 margin 으로 버튼을 겹치면 높이·폭이 바뀔 때마다 어긋난다.
"""
from __future__ import annotations

import streamlit as st

from tp_client import HOME, get, go, logout, ss
from tp_kit import esc, html, icon, totop

CUSTOMER_NAV = [("browse", "둘러보기", ":material/travel_explore:"), ("reports", "내 검증서", ":material/verified:"),
                ("chat", "물어보기", ":material/forum:"), ("profile", "내 정보", ":material/person:")]
STAFF_NAV = {"appraiser": [("line", "검증 라인", ":material/view_kanban:"), ("trace", "실행 추적", ":material/account_tree:")],
             "auditor": [("auditq", "품질감사 큐", ":material/verified_user:"), ("line", "검증 라인", ":material/view_kanban:"),
                         ("trace", "실행 추적", ":material/account_tree:"), ("audit", "감사 로그", ":material/history_edu:")],
             "counselor": [("tickets", "상담 연결", ":material/support_agent:"), ("line", "검증서 조회", ":material/description:")],
             "ops": [("ops", "운영 콘솔", ":material/monitoring:"), ("line", "검증 라인", ":material/view_kanban:"),
                     ("trace", "실행 추적", ":material/account_tree:")]}
ROLE_KO = {"customer": "여행자", "appraiser": "검증 컨설턴트", "auditor": "품질감사", "counselor": "고객상담", "ops": "플랫폼 운영"}


def brand_html(dark: bool = False) -> str:
    return (f'<span class="inline-flex items-center gap-2.5"><span class="tp-mark h-9 w-9"></span><span class="leading-none">'
            f'<b class="block text-[1.15rem] font-black tracking-tight {"text-white" if dark else "text-night"}">TRIPPICK</b>'
            f'<small class="mt-1 block text-[.62rem] font-bold tracking-[.2em] {"text-teal-light" if dark else "text-teal"}">여행 계획 검증</small></span></span>')


def topbar() -> None:
    u = ss.user
    with st.container(key="tp-topbar", horizontal=True, vertical_alignment="center"):
        if st.button("TRIPPICK", key="logo", type="tertiary", help="처음으로"):
            go(HOME[u["role"]] if u else "landing", vid=None, rid=None, sel=None)
        if not u:
            if ss.page == "landing":
                html('<nav class="tp-navlinks flex items-center gap-1 pl-3"><a href="#pkgs">검증 패키지</a><a href="#how">검증 과정</a>'
                     '<a href="#trust">믿을 수 있는 이유</a><a href="#honest">AI가 하지 않는 말</a></nav>', width="content")
            st.space("stretch")
            if st.button("로그인", key="top_login", type="tertiary", icon=":material/login:"):
                go("login")
            if st.button("무료로 시작하기", key="top_signup", type="primary"):
                go("signup")
            return
        items = CUSTOMER_NAV if u["role"] == "customer" else STAFF_NAV[u["role"]]
        badge = {}
        if u["role"] == "customer":     # 고객 앱 페이지도 이 목록을 쓴다(한 번만 부른다)
            ss.my_runs = (get("/my/runs", {}) or {}).get("runs", [])
            n = sum(r["status"] == "published" for r in ss.my_runs)     # 발행됐고 예약 결정을 기다리는 검증서
            badge = {"reports": f" · {n}"} if n else {}
        with st.container(key="tp-nav", horizontal=True, vertical_alignment="center", gap=None):
            for key, label, ic in items:
                if st.button(label + badge.get(key, ""), key=f"nav_{key}", icon=ic, type="primary" if ss.page == key else "tertiary"):
                    go(key, vid=None, rid=None, sel=None, need_stepup=False)
        st.space("stretch")
        html(f'''<div class="tp-hide-sm flex items-center gap-2.5"><span class="flex h-9 w-9 items-center justify-center rounded-full bg-night text-[.8rem] font-bold text-white">
          {esc((u.get("name") or "?")[-2:])}</span><span class="leading-tight"><b class="block text-sm text-night">{esc(u["name"])}</b>
          <span class="text-[.72rem] text-sub">{esc(u.get("title") or ROLE_KO.get(u["role"], ""))}</span></span></div>''', width="content")
        if st.button("로그아웃", key="nav_out", type="tertiary", icon=":material/logout:"):
            logout()


def flash() -> None:
    if ss.flash:
        html(f'<div class="flex items-center gap-3 rounded-2xl border border-leaf/30 bg-leaf-soft px-4 py-3 text-sm font-semibold text-leaf">'
             f'{icon("circle-check")}<span>{esc(ss.flash)}</span></div>')
        ss.flash = None


def footer(today: str = "", golden: float | None = None) -> None:
    gold = f" · 골든셋 통과율 {int(golden * 100)}%" if golden is not None else ""
    html(f'''<footer class="tp-footer"><div class="mx-auto grid max-w-site gap-8 px-5 py-12 md:grid-cols-[2fr_1fr_1fr_1fr] md:px-10">
      <div>{brand_html(True)}<p class="mt-4 text-[.8rem] leading-6 text-[#8fa6ba]">트립픽트래블 주식회사(가상)<br>여행 계획 검증 멀티에이전트 플랫폼<br>
        이 사이트의 모든 회사·인물·패키지·가격·이력은 교육용 가상 데이터입니다.</p></div>
      <div><h5>서비스</h5><a href="#pkgs">검증 패키지</a><a href="#how">검증 과정</a><a href="#trust">검증 기준</a></div>
      <div><h5>고객 지원</h5><span>AI 물어보기(로그인)</span><span>상담원 연결(로그인)</span><span>예약금 환불 규정</span></div>
      <div><h5>제휴</h5><span>여유캐피탈 · 여행 할부</span><span>안심여행보험 · 여행자 보험</span><span>품질 지표 공개</span></div></div>
      <div class="border-t border-white/10"><div class="mx-auto flex max-w-site flex-wrap items-center justify-between gap-2 px-5 py-5 text-[.75rem] text-[#6f8798] md:px-10">
        <span>© 2027 TRIPPICK by 트립픽트래블(가상) · 교육용 가상 서비스</span>
        <span>{f"기준일 {esc(today)}" if today else ""}{gold} · 사진 Unsplash · 아이콘 Font Awesome</span>{totop()}</div></div></footer>''')
