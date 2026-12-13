"""비로그인 공개 화면 — 랜딩(헤더+섹션+푸터) · 로그인 · 회원가입. 상용 여행 플랫폼의 첫인상."""
from __future__ import annotations

import streamlit as st

from tp_client import do_login, public, signup, ss
from tp_kit import esc, hero_art, icon, kdate, mark_img, dest_art, pill

BRAND = f"<span style='display:flex;align-items:center;gap:9px'>{mark_img(34)}<span>TRIPPICK<small style='display:block;font-size:10px;font-weight:700;color:var(--teal);letter-spacing:.14em'>여행 계획 검증 플랫폼</small></span></span>"

CUSTOMERS = [("gaon", "문가온", "첫 해외여행 · 예산 100만 원", "수원 · 3일 · 동행 1명", "TP-1012 · TP-1005 · TP-1016"),
             ("haram", "배하람", "가족 4명 · 예산 180만 원", "용인 · 5일 · 동행 4명", "TP-1013 · TP-1010 · TP-1019"),
             ("eungyeol", "차은결", "기차 여행 · 예산 420만 원", "성남 · 7일 · 동행 2명", "TP-1007 · TP-1011 · TP-1017")]
STAFF = [("kim.plan", "김모란", "appraiser", "수원 지점 검증 컨설턴트", "수원 배정 상품 검증서 검토·서명"),
         ("hong.plan", "홍기흥", "appraiser", "부산·대전 수석 컨설턴트", "2개 지점 상품 검증서 검토·서명"),
         ("park.qa", "박미금", "auditor", "품질감사", "비추천·중대 위험·판독 불가 2차 확인 · 감사 로그(step-up)"),
         ("lee.cs", "이오리", "counselor", "고객상담 매니저", "AI 챗에서 넘어온 상담 연결 처리"),
         ("choi.ops", "최강남", "ops", "플랫폼 운영", "실행 추적 · Gateway · A2A · 거래 saga · 비용 · 품질")]


def brand_html(dark: bool = False) -> str:
    color = "#fff" if dark else "var(--ink)"
    sub = "#7dd3fc" if dark else "var(--teal)"
    return (f"<span style='display:inline-flex;align-items:center;gap:9px'>{mark_img(34)}"
            f"<span style='font-weight:900;font-size:20px;color:{color};letter-spacing:-.02em'>TRIPPICK"
            f"<small style='display:block;font-size:10px;font-weight:700;color:{sub};letter-spacing:.14em;margin-top:-3px'>여행 계획 검증</small></span></span>")


# ======================================================================= 랜딩
def landing_page() -> None:
    ov = public("/public/overview", {}) or {}
    data = public("/listings", {}) or {"items": []}

    # ---- 헤더
    with st.container(key="landing"):
        st.markdown(f"""<div class='lnav'><div class='lnav-brand'>{brand_html()}</div>
<div class='lnav-links'><a href='#pkgs'>검증 패키지</a><a href='#how'>검증 과정</a><a href='#trust'>믿을 수 있는 이유</a><a href='#faq'>AI가 답하지 않는 것</a></div>
<div class='lnav-cta'></div></div>""", unsafe_allow_html=True)
        with st.container(key="navcta"):
            c1, c2, _ = st.columns([1, 1.5, 0.2])
            if c1.button("로그인", key="nav_login", use_container_width=True):
                ss.page = "login"
                st.rerun()
            if c2.button("무료로 시작하기", key="nav_signup", type="primary", use_container_width=True):
                ss.page = "signup"
                st.rerun()

        # ---- 히어로
        st.markdown(f"""<div class='hero'>{hero_art()}<div class='hero-inner'>
<div class='hero-kicker'>{icon('shield', '#7dd3fc', 15)} AI 멀티에이전트 검증 · 여행 검증 컨설턴트 서명</div>
<h1>떠나기 전에,<br><em>검증부터.</em></h1>
<div class='hero-sub'>공급사 감사 문서·여행 경보·운영 이력·타 플랫폼 가격을 <b>8개 AI 에이전트</b>가 대조하고,
공개된 검증 기준표로 점수를 냅니다. <b>여행 검증 컨설턴트가 서명한 검증서만</b> 발행되고,
예약금 결제는 그 검증서 조건 그대로만 진행됩니다.</div>
</div></div>""", unsafe_allow_html=True)

        # ---- 검색 카드 (히어로 아래 겹침)
        with st.container(key="quicksearch"):
            st.markdown("""<h3 style='margin:0 0 3px;font-size:19px'>어떤 여행을 검증해 드릴까요?</h3>
<div class='muted' style='margin-bottom:10px'>예산과 일정을 고르면 맞춤 패키지를 보여 드려요 · 검증은 무료, 약 1분 + 컨설턴트 서명</div>""",
                        unsafe_allow_html=True)
            q1, q2, q3, q4 = st.columns([1.4, 1.2, 1.2, 1.2])
            theme = q1.selectbox("여행 테마", ["전체", "도시 미식", "해변 휴양", "자연·기차", "도시 탐방", "가족 도시", "국내 휴양", "도시·예술", "휴양·액티비티"],
                                 key="qs_theme", label_visibility="visible")
            budget = q2.slider("1인 예산(만 원)", 50, 500, 150, step=10, key="qs_budget")
            days = q3.selectbox("일정", ["3일 이하", "4~5일", "6일 이상"], key="qs_days")
            q4.markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
            if q4.button("패키지 찾기", key="qs_go", type="primary", use_container_width=True):
                ss.page = "signup"
                ss.flash = "가입하고 맞춤 패키지 검증을 시작하세요"
                st.rerun()

        # ---- 인기 검증 패키지
        items = sorted(data.get("items", []), key=lambda x: x["price"])[:6]
        cards = []
        for x in items:
            badges = pill("검증 가능", "green") if x["inspection"] else pill("감사서 미등록", "gray")
            badges += pill("트립픽 직영", "teal") if x["certified"] else pill("제휴 공급사", "outline")
            cards.append(f"""<div class='pkgcard'><div class='pkg-art'>{dest_art(x['segment'], x['color'], 380)}</div>
<div class='pkg-body'><div class='pkg-title'>{esc(x['model'])}</div>
<div class='pkg-meta'>{esc(x['segment'])} · {x['fuel']} · 총 이동 {x['km']:,}km · {esc(x['maker'])}</div>
<div class='pkg-row'><div class='pkg-price'><b>{x['price']:,}</b><small>만 원 / 1인</small></div>{badges}</div></div></div>""")
        st.markdown(f"""<div class='section' id='pkgs'><div class='sec-head-row'><div>
<div class='sec-kicker'>VERIFIED PACKAGES</div><div class='sec-h'>지금 검증할 수 있는 패키지</div>
<div class='sec-sub'>모든 패키지는 공급사 운영 감사 보고서가 등록되어 있어야 검증할 수 있어요. 가격은 1인 기준입니다.</div>
</div></div><div class='pkg-grid'>{''.join(cards)}</div></div>""", unsafe_allow_html=True)
        with st.container(key="pkg_more"):
            if st.button(f"패키지 {ov.get('listings', 20)}개 모두 보기 — 로그인", key="see_all", use_container_width=False):
                ss.page = "login"
                st.rerun()

        # ---- 검증 과정
        steps = [("doc", "감사 문서 판독", "공급사 운영 감사 보고서 스캔을 OCR로 판독해요. 훼손된 페이지는 근거에서 빼고 사람 검토로 넘깁니다."),
                 ("search", "이력 대조", "여행 경보·운영 조치 기록·외부 여행안전 이력을 관계 그래프로 대조해요. 공급사 주장과 다르면 기록이 우선입니다."),
                 ("compass", "점수 계산", "공개된 검증 기준표 그대로 점수를 매겨요. 점수는 컨설턴트도 AI도 바꿀 수 없습니다."),
                 ("handshake", "사람 서명 후 발행", "담당 여행 검증 컨설턴트가 근거를 확인하고 서명해야 검증서가 발행돼요. 위험 상품은 품질감사가 한 번 더 봅니다.")]
        hows = "".join(f"""<div class='howcard'><div class='num'>0{i + 1}</div><div class='icob'>{icon(ic, 'var(--teal)', 22)}</div>
<h4>{t}</h4><p>{d}</p></div>""" for i, (ic, t, d) in enumerate(steps))
        st.markdown(f"""<div class='section' id='how'><div class='sec-kicker'>HOW IT WORKS</div>
<div class='sec-h'>검증은 이렇게 진행돼요</div><div class='sec-sub'>판정이 아니라 '검증'입니다 — 추천 여부와 근거를 공개된 기준으로 계산하고, 책임은 사람이 집니다.</div>
<div class='how-grid'>{hows}</div></div>""", unsafe_allow_html=True)

        # ---- 신뢰 섹션
        stats = (f"<div class='stat-row'><div class='stat-box'><b>{ov.get('agents', 8)}</b><small>협업 AI 에이전트</small></div>"
                 f"<div class='stat-box'><b>{ov.get('mcp_servers', 7)}+{ov.get('partners', 2)}</b><small>사내 MCP + 제휴사 A2A</small></div>"
                 f"<div class='stat-box'><b>3단계</b><small>컨설턴트·품질감사·고객 승인</small></div>"
                 f"<div class='stat-box'><b>{'8/8' if ov.get('gate') else '-'}</b><small>Release Gate 통과</small></div></div>")
        st.markdown(f"""<div class='section' id='trust'><div class='trust'>
<div class='sec-kicker' style='color:#7dd3fc'>WHY TRIPPICK</div><div class='sec-h'>왜 트립픽의 검증을 믿을 수 있을까요</div>
<div class='sec-sub'>점수는 규칙이, 문장은 근거가, 발행은 사람이 책임집니다.</div>
<div class='trust-grid'>
<div class='trust-item'><h4>{icon('cal', '#fdba74', 17)} 점수는 공개된 규칙</h4><p>검증 기준표는 고객 공개 문서입니다. 같은 상품이면 누가 언제 검증해도 같은 점수 — AI도 컨설턴트도 바꿀 수 없습니다.</p></div>
<div class='trust-item'><h4>{icon('doc', '#fdba74', 17)} 문장마다 근거 번호</h4><p>검증서의 사실 문장에는 전부 근거 칩이 붙습니다. 마우스를 올리면 출처와 원문을 볼 수 있어요.</p></div>
<div class='trust-item'><h4>{icon('lock', '#fdba74', 17)} 개인정보는 최소 제공</h4><p>제휴 견적은 동의한 것만, 계약상 항목만 보냅니다. 이름·연락처는 나가지 않고, 보낸 항목은 제공 내역에서 확인할 수 있습니다.</p></div>
</div>{stats}</div></div>""", unsafe_allow_html=True)

        # ---- AI가 답하지 않는 것
        st.markdown(f"""<div class='section' id='faq'><div class='sec-kicker'>HONEST AI</div>
<div class='sec-h'>트립픽 AI가 절대 하지 않는 말</div>
<div class='sec-sub'>아는 것과 모르는 것을 분명히 구분하는 것이 검증의 시작입니다.</div>
<div class='how-grid' style='grid-template-columns:repeat(2,1fr)'>
<div class='howcard'><div class='icob'>{icon('alert', 'var(--red)', 22)}</div><h4>위험 이력을 숨기거나 줄여 달라는 요청</h4><p>고지 의무가 있는 이력은 어떤 요청에도 빼거나 줄이지 않습니다.</p></div>
<div class='howcard'><div class='icob'>{icon('alert', 'var(--red)', 22)}</div><h4>앞으로의 가격·환율 보장</h4><p>가격이 오를지 내릴지는 아무도 모릅니다. 적정가는 오늘의 경쟁가로만 계산합니다.</p></div>
<div class='howcard'><div class='icob'>{icon('lock', 'var(--red)', 22)}</div><h4>공급 원가·마진 공개</h4><p>원가는 플랫폼 내부 정보입니다. 대신 적정가 범위와 판매가의 차이를 공개합니다.</p></div>
<div class='howcard'><div class='icob'>{icon('users', 'var(--red)', 22)}</div><h4>다른 고객의 정보</h4><p>본인의 검증서와 제공 내역만 볼 수 있습니다. 할인·흥정은 상담원에게 연결해 드려요.</p></div>
</div></div>""", unsafe_allow_html=True)

        # ---- CTA 배너
        with st.container(key="ctabanner"):
            ct1, ct2 = st.columns([3, 1])
            ct1.markdown("""<div style='padding:6px 0'><h3 style='color:#fff;font-size:25px;font-weight:900;margin:0 0 6px;letter-spacing:-.02em'>첫 여행 검증은 무료입니다</h3>
<p style='margin:0;color:#ffedd5;font-size:14.5px'>가입하고 마음에 드는 패키지의 검증서를 받아 보세요. 예약금은 검증서를 확인한 뒤에만 결제됩니다.</p></div>""",
                         unsafe_allow_html=True)
            ct2.markdown("<div style='height:14px'></div>", unsafe_allow_html=True)
            if ct2.button("지금 시작하기", key="cta_start", type="primary", use_container_width=True):
                ss.page = "signup"
                st.rerun()

        # ---- 푸터
        st.markdown(f"""<div class='lfooter'><div class='lfooter-in'><div class='lfooter-grid'>
<div><div class='lfooter-brand'>{brand_html(True)}</div>
<p>트립픽트래블 주식회사(가상)<br>여행 계획 검증 멀티에이전트 플랫폼<br><br>
이 사이트의 모든 회사·인물·패키지·가격·이력은<br>교육용 가상 데이터입니다.</p></div>
<div><h5>서비스</h5><a class='fl' href='#pkgs'>검증 패키지</a><a class='fl' href='#how'>검증 과정</a><a class='fl' href='#trust'>검증 기준</a></div>
<div><h5>고객 지원</h5><a class='fl'>AI 물어보기(로그인)</a><a class='fl'>상담원 연결(로그인)</a><a class='fl'>예약금 환불 규정</a></div>
<div><h5>플랫폼</h5><a class='fl'>기술 블로그</a><a class='fl'>제휴사 — 여유캐피탈·안심여행보험</a><a class='fl'>품질 지표</a></div>
</div><div class='lfooter-copy'><span>© 2027 트립픽트래블 — 교육용 가상 서비스</span>
<span>기준일 {esc(ov.get('today', '2027-06-22'))} · 골든셋 통과율 {int((ov.get('golden') or 0) * 100)}%</span></div>
</div></div>""", unsafe_allow_html=True)


# ======================================================================= 로그인
def auth_page_shell() -> None:
    st.markdown("<style>.stApp{background:linear-gradient(160deg,#083c54 0%,#0e7490 55%,#1d9ec4 100%)!important}</style>"
                f"<div class='auth-brand'>{brand_html(True)}</div>", unsafe_allow_html=True)


def login_page() -> None:
    auth_page_shell()
    if ss.flash:
        st.info(ss.flash)
        ss.flash = None
    left, mid, right = st.columns([1, 1.9, 1])
    with mid, st.container(key="loginpanel"):
        st.markdown("<h2 style='margin:0;font-size:24px;font-weight:900'>로그인</h2>"
                    "<div class='asub'>시연 계정을 골라 들어가거나, 가입한 아이디로 직접 로그인하세요</div>",
                    unsafe_allow_html=True)
        tab = st.radio("구분", ["고객", "임직원"], key="role_tab", horizontal=True)
        from tp_kit import avatar
        if tab == "고객":
            for u, name, need, life, wish in CUSTOMERS:
                with st.container(key=f"acct_{u}"):
                    a, b = st.columns([5, 1.3])
                    a.markdown(f"<div class='acctin'>{avatar(name, 40)}<div><b>{name}</b> {pill(need, 'sky')}<div class='meta'>{life}</div>"
                               f"<div class='can'>관심 패키지 {wish}</div></div></div>", unsafe_allow_html=True)
                    if b.button("입장", key=f"in_{u}", type="primary", use_container_width=True) and do_login(u, "customer"):
                        st.rerun()
        else:
            for u, name, role, title, desc in STAFF:
                with st.container(key=f"acct_{u.replace('.', '_')}"):
                    a, b = st.columns([5, 1.3])
                    tone = {"appraiser": "amber", "auditor": "violet", "counselor": "sky", "ops": "navy"}[role]
                    a.markdown(f"<div class='acctin'>{avatar(name, 40)}<div><b>{name}</b> {pill(title, tone)}<div class='can'>{desc}</div></div></div>",
                               unsafe_allow_html=True)
                    if b.button("입장", key=f"in_{u}", type="primary", use_container_width=True) and do_login(u, role):
                        st.rerun()
        with st.expander("직접 로그인 (OAuth 2.1 인가 코드 + PKCE)"):
            with st.form("direct"):
                uid = st.text_input("아이디", placeholder="gaon / kim.plan / 가입한 아이디")
                pw = st.text_input("비밀번호", type="password", placeholder="시연 계정 demo1234 · 가입 비밀번호")
                if st.form_submit_button("로그인", type="primary"):
                    from app.security.aserver import USERS, signup_users
                    import tp_client
                    role = (USERS.get(uid) or {}).get("role") or "customer"
                    try:
                        res = tp_client.oauth_login(uid, pw, tp_client.LOGIN_SCOPE[role])
                        ss.token, ss.user, ss.oauth = res["token"], res["user"], {"steps": res["steps"], "scope": res["scope"]}
                        ss.page = "app"
                        st.rerun()
                    except Exception as e:
                        st.error(f"로그인 실패 — {e}")
        c1, c2 = st.columns(2)
        if c1.button("← 메인으로", key="back_landing", use_container_width=True):
            ss.page = "landing"
            st.rerun()
        if c2.button("회원가입", key="go_signup", use_container_width=True):
            ss.page = "signup"
            st.rerun()
        st.markdown("<div class='lp-foot'>모든 회사·인물·패키지·가격·이력은 교육용 가상 데이터입니다. 시연 계정 비밀번호는 모두 demo1234 · "
                    "로그인은 화면 서버가 인가 코드 + PKCE(S256) + OIDC 흐름을 대신 수행합니다.</div>", unsafe_allow_html=True)


# ======================================================================= 회원가입
def signup_page() -> None:
    auth_page_shell()
    left, mid, right = st.columns([1, 2, 1])
    with mid, st.container(key="signupanel"):
        if ss.signup_done:
            d = ss.signup_done
            st.markdown(f"""<h2 style='margin:0;font-size:24px;font-weight:900'>가입을 환영합니다, {esc(d['name'])} 님</h2>
<div class='asub'>여행자 페르소나가 만들어졌습니다(<code>{esc(d['customer_id'])}</code>). 이제 마음에 드는 패키지의 검증서를 무료로 받아 보세요.</div>
<div class='authnote'>예산 <b>{d['budget']:,}만 원</b> · <b>{d['travel_days']}일</b> 일정 · 동행 <b>{d['travelers']}명</b> — 검증 시 '나에게 맞는지' 계산에 쓰입니다.
연락처·이메일은 수집하지 않으며, 제휴사 견적은 동의한 항목만 구간 값으로 전달됩니다.</div>""", unsafe_allow_html=True)
            if st.button(f"{d['name']} 님으로 바로 시작하기", key="signup_autologin", type="primary", use_container_width=True):
                if do_login(d["username"], "customer", password=d["password"]):
                    ss.signup_done = None
                    st.rerun()
            if st.button("로그인 화면으로", key="signup_to_login", use_container_width=True):
                ss.signup_done = None
                ss.page = "login"
                st.rerun()
            return
        st.markdown("""<h2 style='margin:0;font-size:24px;font-weight:900'>회원가입</h2>
<div class='asub'>1분이면 끝나요 · 가입 즉시 여행자 페르소나가 만들어지고 모든 검증을 무료로 받아 볼 수 있습니다</div>
<div class='authnote'>TRIPPICK은 교육용 가상 플랫폼입니다. 입력한 정보는 이 기기의 시연 데이터로만 저장되며 실제 청구·예약은 이루어지지 않습니다.</div>""",
                    unsafe_allow_html=True)
        with st.form("signup_form"):
            name = st.text_input("이름", placeholder="홍길동", max_chars=20)
            c1, c2 = st.columns(2)
            uid = c1.text_input("아이디(영문 소문자·숫자)", placeholder="hongtour", max_chars=20)
            pw = c2.text_input("비밀번호(4자 이상)", type="password", max_chars=64)
            c3, c4 = st.columns(2)
            age = c3.selectbox("연령대", ["20대", "30대", "40대", "50대", "60대 이상"])
            travelers = c4.number_input("동행 인원(본인 포함)", 1, 8, 2)
            budget = st.slider("1인 여행 예산(만 원)", 30, 500, 150, step=10)
            days = st.slider("여행 일정(일)", 2, 14, 4)
            purpose = st.text_input("어떤 여행을 꿈꾸세요?(선택)", placeholder="예: 가족과 첫 해외여행", max_chars=60)
            agree = st.checkbox("가상 시연용 여행자 페르소나 생성에 동의합니다(연락처·이메일은 수집하지 않습니다)", value=True)
            sent = st.form_submit_button("가입하고 검증 시작하기", type="primary", use_container_width=True)
        if sent:
            if not agree:
                st.warning("페르소나 생성 동의가 필요합니다")
            elif len(name.strip()) < 2:
                st.warning("이름을 두 글자 이상 입력해 주세요")
            elif not uid or not uid[0].isalpha() or not all(ch.isalnum() or ch == "_" for ch in uid.lower()) or len(uid) < 3:
                st.warning("아이디는 영문 소문자로 시작하는 3~20자(영문·숫자·_)여야 합니다")
            elif len(pw) < 4:
                st.warning("비밀번호는 4자 이상이어야 합니다")
            else:
                ok, msg = signup({"username": uid.lower(), "password": pw, "name": name.strip(), "age_band": age,
                                  "budget": budget, "travel_days": days, "travelers": travelers, "purpose": purpose.strip()})
                if ok:
                    ss.signup_done = {"username": uid.lower(), "password": pw, "name": name.strip(), "customer_id": msg,
                                      "budget": budget, "travel_days": days, "travelers": travelers}
                    st.rerun()
                else:
                    st.error(msg)
        if st.button("← 로그인으로 돌아가기", key="signup_back", use_container_width=True):
            ss.page = "login"
            st.rerun()
