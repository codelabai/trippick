"""비로그인 공개 화면 — 랜딩 · 로그인 · 회원가입.

랜딩 콘셉트는 '공항 출발 라운지': 히어로 오른쪽에 출발 안내판(스플릿 플랩), 그 아래 탑승권 모양 검색 카드,
패키지는 우표가 붙은 엽서, 검증 과정은 여권 도장, 신뢰 지표는 수하물 태그, CTA 는 절취선이 있는 항공권.
"""
from __future__ import annotations

import streamlit as st

from tp_client import DEMO, DEMO_PASSWORD, go, login, public, signup, ss
from tp_kit import IMG, dest, esc, html, icon, kdate, pill, pkg_img, unsplash
from tp_shell import footer

THEMES = ["전체", "도시 미식", "해변 휴양", "자연·기차", "도시 탐방", "가족 도시", "국내 휴양", "도시·예술", "휴양·액티비티"]
CUSTOMERS = [("gaon", "문가온", "첫 해외여행 · 예산 100만 원", "수원 · 3일 · 동행 1명", "TP-1012 · TP-1005 · TP-1016"),
             ("haram", "배하람", "가족 4명 · 예산 180만 원", "용인 · 5일 · 동행 4명", "TP-1013 · TP-1010 · TP-1019"),
             ("eungyeol", "차은결", "기차 여행 · 예산 420만 원", "성남 · 7일 · 동행 2명", "TP-1007 · TP-1011 · TP-1017")]
STAFF = [("kim.plan", "김모란", "appraiser", "수원 지점 검증 컨설턴트", "수원 배정 상품 검증서 검토·서명"),
         ("hong.plan", "홍기흥", "appraiser", "부산·대전 수석 컨설턴트", "2개 지점 상품 검증서 검토·서명"),
         ("park.qa", "박미금", "auditor", "품질감사", "비추천·중대 위험·판독 불가 2차 확인 · 감사 로그(step-up)"),
         ("lee.cs", "이오리", "counselor", "고객상담 매니저", "AI 챗에서 넘어온 상담 연결 처리"),
         ("choi.ops", "최강남", "ops", "플랫폼 운영", "실행 추적 · Gateway · A2A · 거래 saga · 비용 · 품질")]


# ======================================================================= 랜딩
def departures_board(items: list[dict], today: str) -> str:
    """출발 안내판 — 실제 패키지 목록을 항공편처럼 보여 준다. 시각·게이트는 패키지 코드에서 결정적으로 만든다."""
    flights = []
    for x in items[:7]:
        n = int(x["vid"][-2:])
        flights.append((f"{7 + (n * 7) % 14:02d}:{(n * 25) % 60:02d}", x))
    rows = []
    for hhmm, x in sorted(flights, key=lambda f: f[0]):
        status = ('<span class="st ok">검증 가능</span>' if x["inspection"] else '<span class="st no">감사서 대기</span>')
        rows.append(f'<div class="tr"><span class="flap">{hhmm}</span><span class="dst">{esc(dest(x["model"])["en"])}'
                    f'<small>{esc(x["model"])}</small></span><span class="flap code">{esc(x["vid"][3:])}</span>'
                    f'<span class="br">{esc(x["branch"])}</span>{status}</div>')
    return (f'''<div class="tp-board"><div class="hd"><span>{icon("plane-departure", "mr-2 text-flap")}DEPARTURES <em>출발 안내</em></span>
      <span class="clock">{esc(kdate(today, False) if today else "")}</span></div>
      <div class="tr th"><span>출발</span><span>목적지</span><span>편명</span><span>지점</span><span>상태</span></div>{"".join(rows)}
      <div class="ft">{icon("circle-info", "mr-1.5")}검증 가능 = 공급사 운영 감사 보고서 등록 · 가격은 1인 기준</div></div>''')


def postcard(x: dict) -> str:
    ds = dest(x["model"])
    stamp = ('<span class="pc-stamp ok">VERIFIABLE<b>검증 가능</b></span>' if x["inspection"]
             else '<span class="pc-stamp no">PENDING<b>감사서 대기</b></span>')
    return f'''<div class="tp-postcard"><div class="relative h-48 overflow-hidden">
        <img src="{pkg_img(x["model"], x["vid"], 720, 420)}" alt="{esc(x["model"])}" class="h-full w-full object-cover transition duration-500" loading="lazy">
        <div class="absolute inset-0 bg-gradient-to-t from-night/80 via-transparent to-transparent"></div>{stamp}
        <div class="absolute bottom-3 left-4 flex items-center gap-2 font-mono text-[.8rem] font-bold tracking-widest text-white">
          {ds["dep"]} {icon("plane", "text-coral-light text-[.7rem]")} {ds["arr"]}</div></div>
      <div class="px-5 pb-5 pt-4"><div class="flex items-center justify-between text-[.72rem] font-bold text-sub">
          <span>{esc(x["vid"])} · {esc(x["segment"])}</span><span>{"트립픽 직영" if x["certified"] else "제휴 공급사"}</span></div>
        <h3 class="mt-1.5 text-[1.08rem] font-extrabold text-night">{esc(x["model"])}</h3>
        <div class="mt-1 text-[.78rem] text-sub">{esc(x["fuel"])} · 총 이동 {x["km"]:,}km · {esc(x["maker"])}</div>
        <div class="mt-4 flex items-end justify-between border-t border-dashed border-line pt-3">
          <span class="text-[.72rem] text-muted">1인 기준</span>
          <span class="font-mono text-[1.35rem] font-bold text-night">{x["price"]:,}<small class="ml-1 font-sans text-[.75rem] font-semibold text-sub">만 원</small></span></div></div></div>'''


def landing_page() -> None:
    ov = public("/public/overview", {}) or {}
    items = (public("/listings", {}) or {}).get("items", [])
    today = ov.get("today", "")

    # ---- 히어로: 문구 + CTA | 출발 안내판
    with st.container(key="sec-hero"):
        left, right = st.columns([1.05, .95], gap="large", vertical_alignment="center")
        with left:
            html(f'''<div class="text-white">
              <span class="tp-pill bg-white/10 text-sky-soft ring-1 ring-white/25">{icon("shield-halved")}AI 멀티에이전트 검증 · 컨설턴트 서명</span>
              <h1 class="mt-5 text-[2.4rem] font-black leading-[1.12] tracking-tight text-white sm:text-[3.3rem] lg:text-[4rem]">
                떠나기 전에,<br><span class="text-coral-light">검증부터.</span></h1>
              <p class="mt-2 font-display text-lg italic text-sky-soft/90">Bon voyage — verified before you fly.</p>
              <p class="mt-5 max-w-xl text-[1rem] leading-8 text-[#d3e6f0]">공급사 감사 문서·여행 경보·운영 이력·타 플랫폼 가격을
                <b class="text-white">8개 AI 에이전트</b>가 대조하고 공개된 기준표로 점수를 냅니다.
                <b class="text-white">여행 검증 컨설턴트가 서명한 검증서만</b> 발행되고, 예약금은 그 검증서 조건 그대로만 결제됩니다.</p></div>''')
            with st.container(key="hero-cta", horizontal=True):
                if st.button("패키지 둘러보기", type="primary", key="hero_go", icon=":material/travel_explore:"):
                    go("login")
                if st.button("무료로 시작하기", key="hero_signup", icon=":material/arrow_forward:", icon_position="right"):
                    go("signup")
            html(f'''<div class="mt-7 grid max-w-xl grid-cols-2 gap-4 border-t border-white/15 pt-6 sm:grid-cols-4">
              <div><b class="block font-mono text-2xl text-coral-light">{ov.get("listings", 20)}</b><span class="text-[.75rem] text-[#b7cfdc]">판매 패키지</span></div>
              <div><b class="block font-mono text-2xl text-coral-light">{ov.get("inspected", 11)}</b><span class="text-[.75rem] text-[#b7cfdc]">검증 가능</span></div>
              <div><b class="block font-mono text-2xl text-coral-light">{ov.get("agents", 8)}</b><span class="text-[.75rem] text-[#b7cfdc]">AI 에이전트</span></div>
              <div><b class="block font-mono text-2xl text-coral-light">100%</b><span class="text-[.75rem] text-[#b7cfdc]">서명 후 발행</span></div></div>''')
        with right:
            html(departures_board(sorted(items, key=lambda x: (not x["inspection"], x["vid"])), today))

    # ---- 탑승권 모양 검색 카드(히어로 아래에 겹친다)
    with st.container(key="sec-search"), st.container(key="card-search"):
        html(f'''<div class="flex flex-wrap items-end justify-between gap-2"><div><div class="font-mono text-[.7rem] font-bold tracking-[.25em] text-coral">BOARDING PASS</div>
          <h2 class="mt-1 text-[1.25rem] font-extrabold text-night">어떤 여행을 검증해 드릴까요?</h2></div>
          <span class="text-[.78rem] text-sub">{icon("clock", "mr-1")}검증은 무료 · 약 1분 + 컨설턴트 서명</span></div>''')
        with st.container(key="search-row", horizontal=True, vertical_alignment="bottom"):
            theme = st.selectbox("여행 테마", THEMES, key="qs_theme")
            budget = st.slider("1인 예산(만 원)", 50, 500, 200, step=10, key="qs_budget")
            trans = st.segmented_control("교통", ["전체", "항공", "기차"], default="전체", key="qs_trans")
            if st.button("패키지 찾기", key="qs_go", type="primary", icon=":material/search:"):
                ss.pref = {"theme": theme, "budget": budget, "trans": trans or "전체"}
                ss.flash = "로그인하면 고른 조건으로 패키지를 바로 보여 드려요"
                go("login")

    # ---- 엽서형 인기 패키지
    picks = sorted(items, key=lambda x: (not x["inspection"], x["price"]))[:6]
    html(f'''<section id="pkgs" class="tp-section !pb-6"><div class="flex flex-col gap-3 md:flex-row md:items-end md:justify-between">
      <div><div class="tp-eyebrow">VERIFIED PACKAGES</div><h2 class="tp-title mt-3 text-[1.7rem] md:text-[2.3rem]">지금 검증할 수 있는 패키지</h2>
        <p class="mt-3 max-w-2xl text-sub">공급사 운영 감사 보고서가 등록된 패키지부터 보여 드려요. 검증서는 컨설턴트 서명 후 도착합니다.</p></div>
      <span class="font-display text-xl italic text-teal">Postcards from verified trips</span></div>
      <div class="mt-10 grid gap-6 sm:grid-cols-2 lg:grid-cols-3">{"".join(postcard(x) for x in picks)}</div></section>''')
    with st.container(key="sec-more", horizontal=True, horizontal_alignment="center"):
        if st.button(f"패키지 {ov.get('listings', len(items))}개 모두 보기", key="see_all", icon=":material/arrow_forward:", icon_position="right"):
            go("login")

    # ---- 검증 과정: 여권 도장
    steps = [("magnifying-glass", "STAMP 01", "감사 문서 판독", "공급사 운영 감사 보고서 스캔을 OCR 로 판독해요. 훼손된 페이지는 근거에서 빼고 사람 검토로 넘깁니다."),
             ("route", "STAMP 02", "이력 대조", "여행 경보·운영 조치 기록·외부 여행안전 이력을 관계 그래프로 대조해요. 공급사 주장과 다르면 기록이 우선입니다."),
             ("scale-balanced", "STAMP 03", "점수 계산", "공개된 검증 기준표 그대로 점수를 매겨요. 점수는 컨설턴트도 AI 도 바꿀 수 없습니다."),
             ("signature", "STAMP 04", "사람 서명 후 발행", "담당 컨설턴트가 근거를 확인하고 서명해야 발행돼요. 위험 상품은 품질감사가 한 번 더 봅니다.")]
    stamps = "".join(f'''<div class="tp-visa"><span class="seal s{i}">{icon(ic)}<small>{no}</small></span>
        <h3 class="mt-4 text-[1.02rem] font-extrabold text-night">{t}</h3><p class="mt-2 text-[.85rem] leading-7 text-sub">{d}</p></div>'''
                     for i, (ic, no, t, d) in enumerate(steps))
    html(f'''<div class="bg-white"><section id="how" class="tp-section"><div class="mx-auto max-w-2xl text-center"><div class="tp-eyebrow">HOW IT WORKS</div>
      <h2 class="tp-title mt-3 text-[1.7rem] md:text-[2.3rem]">검증은 여권에 도장 찍듯, 네 단계</h2>
      <p class="mt-3 text-sub">판정이 아니라 '검증'입니다 — 추천 여부와 근거를 공개 기준으로 계산하고, 책임은 사람이 집니다.</p></div>
      <div class="tp-passport mt-12"><div class="grid gap-8 sm:grid-cols-2 lg:grid-cols-4">{stamps}</div></div></section></div>''')

    # ---- 신뢰: 수하물 태그 지표 + 원칙
    tags = [(f"{ov.get('agents', 8)}", "협업 AI 에이전트"), (f"{ov.get('mcp_servers', 7)}+{ov.get('partners', 2)}", "사내 MCP + 제휴사 A2A"),
            ("3단계", "컨설턴트·품질감사·고객 승인"), ("8/8" if ov.get("gate") else "-", "Release Gate 통과")]
    tag_html = "".join(f'<div class="tp-tag"><i class="hole"></i><b>{v}</b><span>{esc(k)}</span></div>' for v, k in tags)
    html(f'''<section id="trust" class="tp-trust"><div class="tp-section grid items-center gap-12 lg:grid-cols-[1.1fr_.9fr]">
      <div><div class="tp-eyebrow !text-sky">WHY TRIPPICK</div><h2 class="mt-3 text-[1.7rem] font-extrabold tracking-tight text-white md:text-[2.3rem]">왜 트립픽의 검증을 믿을 수 있을까요</h2>
        <p class="mt-3 text-[#b7cfdc]">점수는 규칙이, 문장은 근거가, 발행은 사람이 책임집니다.</p>
        <ul class="mt-8 space-y-5">
          <li class="flex gap-4"><span class="tp-ico">{icon("scale-balanced")}</span><div><b class="text-white">점수는 공개된 규칙</b><p class="mt-1 text-[.88rem] leading-7 text-[#b7cfdc]">검증 기준표는 고객 공개 문서입니다. 같은 상품이면 누가 언제 검증해도 같은 점수 — AI 도 컨설턴트도 바꿀 수 없습니다.</p></div></li>
          <li class="flex gap-4"><span class="tp-ico">{icon("quote-right")}</span><div><b class="text-white">문장마다 근거 번호</b><p class="mt-1 text-[.88rem] leading-7 text-[#b7cfdc]">검증서의 사실 문장에는 전부 근거 칩이 붙습니다. 마우스를 올리면 출처와 원문을 볼 수 있어요.</p></div></li>
          <li class="flex gap-4"><span class="tp-ico">{icon("user-shield")}</span><div><b class="text-white">개인정보는 최소 제공</b><p class="mt-1 text-[.88rem] leading-7 text-[#b7cfdc]">제휴 견적은 동의한 것만, 계약상 항목만 보냅니다. 이름·연락처는 나가지 않고, 보낸 항목은 제공 내역에서 확인합니다.</p></div></li></ul></div>
      <div class="grid grid-cols-2 gap-5">{tag_html}</div></div></section>''')

    # ---- AI 가 하지 않는 말: 탑승 금지 목록
    nofly = [("eye-slash", "위험 이력을 숨기거나 줄여 달라는 요청", "고지 의무가 있는 이력은 어떤 요청에도 빼거나 줄이지 않습니다."),
             ("chart-line", "앞으로의 가격·환율 보장", "가격이 오를지 내릴지는 아무도 모릅니다. 적정가는 오늘의 경쟁가로만 계산합니다."),
             ("lock", "공급 원가·마진 공개", "원가는 플랫폼 내부 정보입니다. 대신 적정가 범위와 판매가의 차이를 공개합니다."),
             ("users-slash", "다른 고객의 정보", "본인의 검증서와 제공 내역만 볼 수 있습니다. 할인·흥정은 상담원에게 연결해 드려요.")]
    cards = "".join(f'''<div class="tp-card tp-card-hover flex gap-4"><span class="flex h-11 w-11 flex-none items-center justify-center rounded-xl bg-rose-soft text-rose">{icon(ic)}</span>
        <div><h3 class="font-extrabold text-night">{t}</h3><p class="mt-1.5 text-[.86rem] leading-7 text-sub">{d}</p></div></div>''' for ic, t, d in nofly)
    html(f'''<section id="honest" class="tp-section"><div class="grid gap-10 lg:grid-cols-[.8fr_1.2fr]">
      <div><div class="tp-eyebrow !text-rose">NO-FLY LIST</div><h2 class="tp-title mt-3 text-[1.7rem] md:text-[2.3rem]">트립픽 AI 가<br>절대 하지 않는 말</h2>
        <p class="mt-4 text-sub">아는 것과 모르는 것을 분명히 구분하는 것이 검증의 시작입니다. 이 네 가지는 탑승 금지 목록에 올라 있어요.</p>
        <p class="mt-6 font-pen text-[1.7rem] leading-snug text-teal">"모르는 건 모른다고,<br>위험한 건 위험하다고."</p></div>
      <div class="grid gap-4 sm:grid-cols-2">{cards}</div></div></section>''')

    # ---- CTA: 절취선 항공권
    with st.container(key="sec-cta"), st.container(key="card-ticket", horizontal=True, vertical_alignment="center"):
        html('''<div><div class="font-mono text-[.72rem] font-bold tracking-[.25em] text-coral">ADMIT ONE · FREE</div>
          <h2 class="mt-2 text-[1.5rem] font-black tracking-tight text-night md:text-[2rem]">첫 여행 검증은 무료입니다</h2>
          <p class="mt-2 text-[.92rem] text-sub">가입하고 마음에 드는 패키지의 검증서를 받아 보세요. 예약금은 검증서를 확인한 뒤에만 결제됩니다.</p></div>''')
        with st.container(key="cta-btns", horizontal=True, horizontal_alignment="right"):
            if st.button("지금 시작하기", key="cta_start", type="primary", icon=":material/rocket_launch:"):
                go("signup")
            if st.button("시연 계정으로 로그인", key="cta_login"):
                go("login")
    footer(today, ov.get("golden"))


# ======================================================================= 인증 화면 공통
def auth_visual(photo: str, eyebrow: str, quote: str, sub: str) -> None:
    html(f'''<div class="tp-authvis"><img src="{unsplash(photo, 1000, 1300)}" alt="" class="absolute inset-0 h-full w-full object-cover">
      <div class="absolute inset-0 bg-gradient-to-t from-night via-night/40 to-night/10"></div>
      <div class="absolute left-7 top-7">{pill("TRIPPICK", "glass", ic="plane-departure")}</div>
      <div class="absolute bottom-0 p-8 text-white"><div class="font-mono text-[.72rem] font-bold tracking-[.25em] text-coral-light">{eyebrow}</div>
        <p class="mt-3 text-[1.6rem] font-extrabold leading-snug">{quote}</p><p class="mt-3 text-sm leading-7 text-[#d3e6f0]">{sub}</p></div></div>''')


def auth_head(eyebrow: str, title: str, desc: str) -> None:
    html(f'''<div><div class="tp-eyebrow">{eyebrow}</div><h1 class="tp-title mt-2 text-[2rem]">{title}</h1>
      <p class="mt-2 text-sm text-sub">{desc}</p></div>''')


def account_row(key: str, name: str, badge: str, tone: str, lines: list[str], btn_key: str) -> bool:
    """시연 계정 한 줄 — 탑승권 그루터기처럼, 카드 안 오른쪽에 '입장' 버튼."""
    from tp_kit import avatar
    with st.container(key=f"acct-{key}", horizontal=True, vertical_alignment="center"):
        html(f'''<div class="flex min-w-0 items-center gap-3">{avatar(name, 42)}<div class="min-w-0 leading-snug">
          <div class="flex flex-wrap items-center gap-1.5"><b class="text-night">{esc(name)}</b>{pill(badge, tone)}</div>
          {"".join(f'<div class="truncate text-[.76rem] {"font-semibold text-teal" if i else "text-sub"}">{esc(t)}</div>' for i, t in enumerate(lines))}</div></div>''')
        return st.button("입장", key=btn_key, type="primary", icon=":material/login:")


# ======================================================================= 로그인
def login_page() -> None:
    """고객 로그인. 임직원은 입구가 다른 '임직원 출입' 화면(?entry=desk)으로 간다 — 인가 서버가 다른 입구의 계정을 거부한다.
    시연 모드(DEMO_LOGIN, 기본 켜짐)에서만 시연 계정 목록이 펼침 칸에 보인다 — 목록 버튼도 같은 로그인 경로를 탄다."""
    with st.container(key="pg-auth"):
        vis, form = st.columns([1, 1.1], gap="large")
        with vis:
            auth_visual(IMG["login"], "WELCOME ABOARD", "창밖 풍경보다 먼저,<br>검증서를 확인하세요.",
                        "로그인은 화면 서버가 OAuth 2.1 인가 코드 + PKCE(S256) + OIDC 흐름을 대신 수행합니다.")
        with form:
            if ss.flash:
                st.info(ss.flash, icon=":material/info:")
                ss.flash = None
            auth_head("SIGN IN", "고객 로그인", "가입한 아이디로 로그인하세요." + (f" 지금은 시연 모드라 시연 계정으로 바로 들어갈 수 있어요(비밀번호 {DEMO_PASSWORD})." if DEMO else ""))
            login_form("app")
            if DEMO:
                demo_accounts("app")
            html('<div class="mt-2 rounded-xl bg-foam px-4 py-2.5 text-[.8rem] leading-6 text-sub">'
                 f'{icon("id-badge", "mr-1.5")}임직원(컨설턴트·품질감사·상담·운영)은 입구가 다른 <b>임직원 출입</b> 화면에서 로그인합니다. '
                 '고객 계정은 그곳에서, 임직원 계정은 여기서 로그인되지 않아요.</div>')
            with st.container(horizontal=True):
                if st.button("메인으로", key="back_landing", type="tertiary", icon=":material/arrow_back:"):
                    go("landing")
                if st.button("아직 회원이 아니신가요? 회원가입", key="go_signup", type="tertiary", icon=":material/person_add:"):
                    go("signup")
                if st.button("임직원 출입 화면으로", key="to_desk", type="tertiary", icon=":material/badge:"):
                    st.query_params["entry"] = "desk"
                    st.rerun()
    footer()


def login_form(entry: str) -> None:
    with st.form(f"login_{entry}", border=False):
        uid = st.text_input("아이디", key=f"uid_{entry}", placeholder="gaon · 가입한 아이디" if entry == "app" else "kim.plan", icon=":material/person:")
        pw = st.text_input("비밀번호", key=f"pw_{entry}", type="password", icon=":material/lock:")
        if st.form_submit_button("로그인", type="primary", width="stretch") and login(uid.strip().lower(), pw, entry):
            st.rerun()


def demo_accounts(entry: str) -> None:
    """시연 모드 전용 — 실제 서비스에는 없는 계정 목록. 버튼은 시연 비밀번호로 같은 로그인 경로를 탄다."""
    rows = CUSTOMERS if entry == "app" else STAFF
    with st.expander(f"시연 계정 {len(rows)}개 — 시연 모드에서만 보여요", icon=":material/science:", expanded=entry == "desk"):
        html(f'<div class="text-[.76rem] text-sub">비밀번호는 모두 <code class="rounded bg-white px-1.5 font-mono">{esc(DEMO_PASSWORD)}</code> · 상용 화면에는 이 목록이 없어요(DEMO_LOGIN=0)</div>')
        if entry == "app":
            for u, name, need, life, wish in CUSTOMERS:
                if account_row(u, name, need, "sky", [life], f"in_{u}") and login(u, DEMO_PASSWORD, entry):
                    st.rerun()
        else:
            for u, name, role, title, desc in STAFF:
                tone = {"appraiser": "amber", "auditor": "violet", "counselor": "sky", "ops": "navy"}[role]
                if account_row(u, name, title, tone, [desc], f"in_{u}") and login(u, DEMO_PASSWORD, entry):
                    st.rerun()


def desk_login() -> None:
    """임직원 전용 출입 화면(?entry=desk). 상용에서는 별도 도메인·사내 SSO·2단계 인증·사내망 제한이 붙는 자리다(docs/06 상용 전환)."""
    with st.container(key="pg-auth"):
        vis, form = st.columns([1, 1.1], gap="large")
        with vis:
            auth_visual(IMG["login"], "STAFF ONLY", "검증 라인으로<br>출근합니다.",
                        "임직원 전용 입구입니다. 고객 계정은 쓸 수 없고, 감사 로그·운영 관리는 비밀번호를 다시 입력해야 10분간 열립니다.")
        with form:
            if ss.flash:
                st.info(ss.flash, icon=":material/info:")
                ss.flash = None
            auth_head("STAFF SIGN IN", "임직원 출입", "컨설턴트 · 품질감사 · 상담 · 운영 계정으로 로그인하세요.")
            login_form("desk")
            if DEMO:
                demo_accounts("desk")
            html('<div class="mt-2 rounded-xl bg-foam px-4 py-2.5 text-[.8rem] leading-6 text-sub">'
                 f'{icon("circle-info", "mr-1.5")}로그인 5회 연속 실패 시 5분 잠금 · 상용 전환 시 사내 SSO(OIDC)·2단계 인증·사내망 접속 제한을 더합니다.</div>')
            if st.button("고객 화면으로 돌아가기", key="to_app", type="tertiary", icon=":material/arrow_back:"):
                st.query_params.clear()
                st.rerun()
    footer()


# ======================================================================= 회원가입
def signup_page() -> None:
    with st.container(key="pg-auth"):
        vis, form = st.columns([1, 1.1], gap="large")
        with vis:
            auth_visual(IMG["signup"], "JOIN TRIPPICK", "첫 여행의 첫 페이지,<br>함께 검증해 드릴게요.",
                        "가입은 무료입니다. 연락처·이메일은 받지 않고, 비밀번호는 인가 서버 원장에 해시로만 저장됩니다.")
        with form:
            if ss.signup_done:
                d = ss.signup_done
                auth_head("WELCOME", f"가입을 환영합니다, {esc(d['name'])} 님",
                          f"여행자 페르소나가 만들어졌습니다({esc(d['customer_id'])}). 이제 패키지 검증서를 무료로 받아 보세요.")
                html(f'''<div class="rounded-2xl bg-sky-soft px-5 py-4 text-[.86rem] leading-7 text-sky-deep">{icon("suitcase-rolling", "mr-1.5")}
                  예산 <b>{d["budget"]:,}만 원</b> · <b>{d["travel_days"]}일</b> 일정 · 동행 <b>{d["travelers"]}명</b> — 검증 때 '나에게 맞는지' 계산에 쓰입니다.
                  제휴사 견적은 동의한 항목만 구간 값으로 전달됩니다.</div>''')
                if st.button(f"{d['name']} 님으로 바로 시작하기", key="signup_autologin", type="primary", width="stretch", icon=":material/flight_takeoff:"):
                    if login(d["username"], d["password"], "app"):
                        ss.signup_done = None
                        ss.pref = {"theme": "전체", "budget": d.get("budget", 500), "trans": "전체"}  # 가입 때 고른 예산을 둘러보기 필터에 반영
                        st.rerun()
                if st.button("로그인 화면으로", key="signup_to_login", type="tertiary"):
                    ss.signup_done = None
                    go("login")
            else:
                auth_head("SIGN UP", "회원가입", "1분이면 끝나요 · 가입 즉시 여행자 페르소나가 만들어지고 모든 검증을 무료로 받아 볼 수 있습니다.")
                with st.form("signup_form", border=False):
                    c1, c2 = st.columns(2)
                    name = c1.text_input("이름", placeholder="홍길동", max_chars=20, icon=":material/badge:")
                    uid = c2.text_input("아이디", placeholder="영문 소문자로 시작 3~20자", max_chars=20, icon=":material/person:")
                    c3, c4 = st.columns(2)
                    pw = c3.text_input("비밀번호(4자 이상)", type="password", max_chars=64, icon=":material/lock:")
                    age = c4.selectbox("연령대", ["20대", "30대", "40대", "50대", "60대 이상"])
                    c5, c6 = st.columns(2)
                    travelers = c5.number_input("동행 인원(본인 포함)", 1, 8, 2)
                    days = c6.slider("여행 일정(일)", 2, 14, 4)
                    budget = st.slider("1인 여행 예산(만 원)", 30, 500, 150, step=10)
                    purpose = st.text_input("어떤 여행을 꿈꾸세요?(선택)", placeholder="예: 가족과 첫 해외여행", max_chars=60)
                    agree = st.checkbox("가상 시연용 여행자 페르소나 생성에 동의합니다(연락처·이메일은 수집하지 않습니다)", value=True)
                    sent = st.form_submit_button("가입하고 검증 시작하기", type="primary", width="stretch", icon=":material/rocket_launch:")
                if sent:
                    uid = uid.strip().lower()
                    if not agree:
                        st.warning("페르소나 생성 동의가 필요합니다")
                    elif len(name.strip()) < 2:
                        st.warning("이름을 두 글자 이상 입력해 주세요")
                    elif not (3 <= len(uid) <= 20 and uid[0].isalpha() and uid.isascii() and all(ch.isalnum() or ch == "_" for ch in uid)):
                        st.warning("아이디는 영문 소문자로 시작하는 3~20자(영문·숫자·_)여야 합니다")
                    elif len(pw) < 4:
                        st.warning("비밀번호는 4자 이상이어야 합니다")
                    else:
                        ok, msg = signup({"username": uid, "password": pw, "name": name.strip(), "age_band": age, "budget": budget,
                                          "travel_days": days, "travelers": travelers, "purpose": purpose.strip()})
                        if ok:
                            ss.signup_done = {"username": uid, "password": pw, "name": name.strip(), "customer_id": msg,
                                              "budget": budget, "travel_days": days, "travelers": travelers}
                            st.rerun()
                        st.error(msg)
                if st.button("이미 계정이 있으신가요? 로그인", key="signup_back", type="tertiary", icon=":material/login:"):
                    go("login")
    footer()
