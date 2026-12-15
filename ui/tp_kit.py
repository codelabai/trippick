"""TRIPPICK 화면 부품 — 디자인 자산 · 배지 · 검증서(탑승권) · 콘솔 도식. 모든 동적 텍스트는 esc() 를 거친다(OWASP LLM05).

- load_assets(): 웹폰트(구글)·아이콘(Font Awesome) → theme.css(위젯·테마 장식) → tailwind.css(유틸리티)
- dest()/pkg_img(): 패키지 이름 → 공항 코드·Unsplash 사진
- bpass()/report(): 여행 계획 검증서 — 머리는 탑승권(노선·점수 게이지·여행 주의등·서명 스탬프), 본문은 근거 칩이 붙은 섹션
- checklist() · timeline() · stagebar() · waterfall() · graph_svg() · kpis() · hbars(): 검증 라인·운영 콘솔
HTML 은 html()(= st.html)로 그린다 — 마크다운을 거치지 않아 들여쓰기·특수문자가 깨지지 않는다.
"""
from __future__ import annotations

import base64
import datetime as dt
import html as _html
import re
from pathlib import Path

import streamlit as st

UI = Path(__file__).resolve().parent
ASSETS = UI / "assets"
WEB_FONTS = ("https://fonts.googleapis.com/css2?family=Playfair+Display:ital,wght@0,700;0,900;1,700&family=Space+Mono:wght@400;700"
             "&family=Nanum+Pen+Script&display=swap",
             "https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.5.2/css/all.min.css")
WEEK = "월화수목금토일"
REF_RE = re.compile(r"\s*\[([A-Z]{2,}[\w\-#]*)\]")

# ---------------------------------------------------------------- 사진 (Unsplash 무료 라이선스)
IMG = {"hero": "1436491865332-7a61a109cc05", "login": "1500835556837-99ac94a94552", "signup": "1488646953014-85cb44e25828",
       "cta": "1476514525535-07fb3b4ae5f1", "trust": "1530521954074-e64f6810b32d", "beach": "1507525428034-b723cf961d3e"}
# 패키지 이름 첫 단어 → (출발 공항, 도착 공항, 영문 표기, 사진 2장 — 같은 상품이 두 공급사에 있으면 번갈아 쓴다)
DEST = {"제주": ("GMP", "CJU", "JEJU", ("1579169825453-8d4b4653cc2c", "1507525428034-b723cf961d3e")),
        "오사카": ("ICN", "KIX", "OSAKA", ("1589452271712-64b8a66c7b71", "1590559899731-a382839e5549")),
        "도쿄": ("ICN", "NRT", "TOKYO", ("1540959733332-eab4deabeeaf", "1503899036084-c55cdd92da26")),
        "다낭": ("ICN", "DAD", "DA NANG", ("1559592413-7cec4d0cae2b", "1583417319070-4a69db38a482")),
        "방콕": ("ICN", "BKK", "BANGKOK", ("1563492065599-3520f775eeed", "1508009603885-50cf7c579365")),
        "타이베이": ("ICN", "TPE", "TAIPEI", ("1470004914212-05527e49370b", "1552993873-0dd1110e025f")),
        "싱가포르": ("ICN", "SIN", "SINGAPORE", ("1525625293386-3f8f99389edd", "1565967511849-76a60a516170")),
        "발리": ("ICN", "DPS", "BALI", ("1537996194471-e657df975ab4", "1555400038-63f5ba517a47")),
        "스위스": ("ICN", "ZRH", "SWISS ALPS", ("1530122037265-a5f1f91d3b99", "1476514525535-07fb3b4ae5f1")),
        "파리": ("ICN", "CDG", "PARIS", ("1502602898657-3e91760cbb34", "1499856871958-5b9627545d1a"))}


def unsplash(photo_id: str, w: int = 1200, h: int | None = None) -> str:
    return f"https://images.unsplash.com/photo-{photo_id}?auto=format&fit=crop&w={w}{f'&h={h}' if h else ''}&q=80"


def dest(model: str) -> dict:
    dep, arr, en, photos = DEST.get((model or "").split(" ")[0], ("ICN", "TRP", "TRIP", (IMG["beach"], IMG["beach"])))
    return {"dep": dep, "arr": arr, "en": en, "photos": photos}


def pkg_img(model: str, vid: str = "", w: int = 800, h: int | None = 520) -> str:
    photos = dest(model)["photos"]
    return unsplash(photos[int(vid[-1]) % 2 if vid[-1:].isdigit() else 0], w, h)


# 맨 위로 버튼(푸터의 data-totop) — Streamlit 은 window 가 아니라 stMain 이 스크롤하므로 가장 가까운 스크롤 컨테이너를 올린다.
# DOMPurify 가 onclick 속성을 지우므로 문서에 위임 리스너를 한 번만 심는다(세션마다 window 플래그로 중복 방지). 담긴 요소는 theme.css 가 숨긴다.
TOTOP_JS = """<script id="totop-js">(() => {
  if (window.__totop) return; window.__totop = true;
  document.addEventListener("click", (ev) => {
    const btn = ev.target.closest && ev.target.closest("[data-totop]");
    if (!btn) return;
    ev.preventDefault();
    const behavior = window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth";
    for (let n = btn.parentElement; n && n !== document.documentElement; n = n.parentElement) {
      const oy = getComputedStyle(n).overflowY;
      if ((oy === "auto" || oy === "scroll" || oy === "overlay") && n.scrollHeight > n.clientHeight + 1) { n.scrollTo({top: 0, behavior}); return; }
    }
    window.scrollTo({top: 0, behavior});
  });
})();</script>"""


def load_assets() -> None:
    """웹폰트·아이콘(@import) → 디자인 시스템(theme.css) → Tailwind 유틸리티 → 로고 마크. 스타일만 있는 st.html 은 공간을 차지하지 않는다."""
    st.html("<style>" + "".join(f'@import url("{u}");' for u in WEB_FONTS) + "</style>")
    st.html(UI / "theme.css")
    st.html(UI / "tailwind.css")
    st.html(TOTOP_JS, unsafe_allow_javascript=True)
    mark = base64.b64encode((ASSETS / "mark.svg").read_bytes()).decode()
    st.html(f'<style>.tp-mark,.st-key-logo button::before{{background-image:url("data:image/svg+xml;base64,{mark}")}}</style>')


def totop() -> str:
    """푸터의 맨 위로 버튼 — 꾸밈은 theme.css 의 .tp-top, 동작은 TOTOP_JS."""
    return ('<button type="button" class="tp-top" data-totop aria-label="맨 위로 이동" title="맨 위로"><span class="tp-top-flap">T</span><span class="tp-top-flap">O</span><span class="tp-top-flap">P</span><i class="fa-solid fa-plane-up tp-top-ic" aria-hidden="true"></i><span class="tp-top-kr">맨 위로</span></button>')


# ---------------------------------------------------------------- 기본 조각
def esc(s) -> str:
    return _html.escape(str(s if s is not None else ""), quote=True)


def html(x: str, width="stretch") -> None:
    st.html(x, width=width)


def icon(name: str, extra: str = "") -> str:
    return f'<i class="fa-solid fa-{name} {extra}"></i>'


TONE = {"gray": "bg-foam text-ink", "teal": "bg-teal text-white", "sky": "bg-sky-soft text-sky-deep", "green": "bg-leaf-soft text-leaf",
        "amber": "bg-amber-soft text-amber", "red": "bg-rose-soft text-rose", "violet": "bg-violet-soft text-violet",
        "navy": "bg-night text-teal-light", "coral": "bg-coral-soft text-coral-dark", "outline": "bg-white text-ink ring-1 ring-line",
        "glass": "bg-white/15 text-white ring-1 ring-white/30"}


def pill(text: str, tone: str = "gray", dot: bool = False, ic: str = "") -> str:
    lead = icon(ic) if ic else ('<i class="tp-dot"></i>' if dot else "")
    return f'<span class="tp-pill {TONE.get(tone, TONE["gray"])}">{lead}{esc(text)}</span>'


def tcode(vid: str, small: bool = False) -> str:
    return f'<span class="tp-code{" sm" if small else ""}">{esc(vid)}</span>'


AV_COLORS = ["#0e7490", "#f97316", "#6d4fe0", "#0f9d63", "#d97706", "#2e6bd9", "#e4478a", "#475467"]


def avatar(name: str, size: int = 34) -> str:
    c = AV_COLORS[sum(map(ord, name or "?")) % len(AV_COLORS)]
    return (f'<span class="tp-av" style="width:{size}px;height:{size}px;background:{c};font-size:{int(size * .38)}px">'
            f'{esc((name or "?")[-2:])}</span>')


def kdate(d, wd: bool = True) -> str:
    x = d if isinstance(d, dt.date) else dt.date.fromisoformat(str(d)[:10])
    return f"{x.year}.{x.month:02d}.{x.day:02d}" + (f" ({WEEK[x.weekday()]})" if wd else "")


def manwon(v) -> str:
    return f"{v:,.0f}만 원" if v is not None else "-"


def won(v) -> str:
    return f"{v:,.0f}원" if v is not None else "-"


VCOLOR = {"추천": "#34d399", "조건부": "#fbbf24", "비추천": "#fb7185", "검증 불가": "#98a2b3"}
VTONE = {"추천": "green", "조건부": "amber", "비추천": "red"}
VLABEL = {"추천": "여행 추천", "조건부": "조건부 추천", "비추천": "여행 비추천"}
SHOWN = ("published", "reserved", "declined", "reserve_failed")      # 고객에게 검증 결과가 공개되는 상태
STATUS_TONE = {"running": "sky", "pending_appraiser": "amber", "pending_audit": "violet", "published": "green", "reserved": "teal",
               "reserve_failed": "red", "declined": "gray", "rejected": "red", "failed": "red"}


def verdict_pill(v, score=None) -> str:
    if isinstance(v, dict):
        score, v = v.get("score"), v.get("verdict")
    if not v:
        return pill("검증 전", "gray")
    return pill(f"{VLABEL.get(v, v)}{f' {score}점' if score is not None else ''}", VTONE.get(v, "gray"), True)


def empty_state(ic: str, title: str, desc: str = "") -> None:
    html(f'''<div class="tp-card flex flex-col items-center gap-2 py-10 text-center">
      <span class="flex h-14 w-14 items-center justify-center rounded-full bg-foam text-xl text-teal">{icon(ic)}</span>
      <b class="mt-1 text-night">{esc(title)}</b><p class="max-w-md text-sm text-sub">{esc(desc)}</p></div>''')


def page_head(eyebrow: str, title: str, desc: str = "", aside: str = "") -> None:
    html(f'''<div class="flex flex-col gap-3 pb-1 md:flex-row md:items-end md:justify-between">
      <div><div class="tp-eyebrow">{eyebrow}</div><h1 class="tp-title mt-1.5 text-[1.6rem] md:text-[2rem]">{title}</h1>
        {f'<p class="mt-1.5 max-w-3xl text-[.92rem] leading-7 text-sub">{desc}</p>' if desc else ""}</div>
      {f'<div class="flex flex-wrap gap-2">{aside}</div>' if aside else ""}</div>''')


def card(title: str, body: str, ic: str = "", extra: str = "") -> str:
    head = f'<h3 class="flex flex-wrap items-center gap-2 text-[.98rem] font-extrabold text-night">{icon(ic, "text-teal") if ic else ""}{title}</h3>'
    return f'<div class="tp-card {extra}">{head}<div class="mt-3 text-[.86rem] leading-7 text-ink">{body}</div></div>'


def table(head: list[str], rows: list[list[str]], empty: str = "기록 없음") -> str:
    """헤더와 행(이미 이스케이프된 HTML 셀). 좁은 화면에서는 가로로 스크롤된다."""
    th = "".join(f"<th>{esc(h)}</th>" for h in head)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    if not rows:
        body = f'<tr><td colspan="{len(head)}" class="text-center text-sub">{esc(empty)}</td></tr>'
    return f'<div class="tp-tbl-wrap"><table class="tp-tbl"><thead><tr>{th}</tr></thead><tbody>{body}</tbody></table></div>'


# ---------------------------------------------------------------- 탑승권: 점수 게이지 + 여행 주의등
def lamps(d: dict) -> list[tuple[str, str, str]]:
    """(Font Awesome 아이콘, 상태 off/amber/red/green, 라벨) — 검증서 데이터에서 주의등을 켠다."""
    f = d.get("facts") or {}
    acc = d.get("accident", "정상")
    fair = d.get("fair") or {}
    fit = (d.get("fit") or {}).get("notes")
    recalls = f.get("pending_recalls") or []
    return [("triangle-exclamation", "amber" if recalls else "off", f"여행 경보 {len(recalls)}건 미조치" if recalls else "여행 경보 이상 없음"),
            ("shield-halved", "red" if "중대" in acc else "amber" if acc != "정상" or f.get("repaired") else "off",
             acc + (f" · 일정 조정 {f.get('repaired')}곳" if f.get("repaired") else "")),
            ("house-flood-water", "red" if f.get("flood") or f.get("total_loss") else "off", "자연재해·입국제한 이력" if f.get("flood") else "자연재해 이력 없음"),
            ("file-shield", "amber" if f.get("review_pages") or f.get("inspection_expired") else "off",
             "감사서 판독 불가" if f.get("review_pages") else "감사 기한 경과" if f.get("inspection_expired") else "감사 보고서 정상"),
            ("handshake", "amber" if (f.get("owners") or 1) >= 3 or f.get("rental") else "off",
             "제휴 공급사 상품" if f.get("rental") else f"공급 계약 변경 {f.get('owners') or 1}회"),
            ("tags", {"저렴": "green", "다소 높음": "amber", "높음": "red"}.get(fair.get("band"), "off"), f"가격 {fair.get('band', '-')}"),
            ("heart", "amber" if fit else "green", "나에게 " + ("주의" if fit else "맞음"))]


def gauge(score, verdict: str) -> str:
    """반원 점수 게이지 — CSS 만으로(conic-gradient 링 + 회전하는 바늘). st.html 은 인라인 SVG 를 지우므로 SVG 를 쓰지 않는다."""
    pct = max(0, min(100, score or 0))
    return (f'<div class="tp-gauge" style="--p:{pct};--c:{VCOLOR.get(verdict, "#98a2b3")}"><i class="zone"></i><i class="fill"></i>'
            f'<i class="needle"></i><i class="hub"></i><b>{"-" if score is None else score}</b>'
            '<span class="t0">0</span><span class="t50">50</span><span class="t100">100</span></div>')


def bpass(d: dict, signed: dict | None = None) -> str:
    """검증서 머리 — 탑승권. 왼쪽: 노선·상품·검증 / 가운데: 점수 게이지 / 오른쪽 그루터기: 여행 주의등. 서명은 여권 스탬프."""
    vd = d.get("verdict") or {}
    ds = dest(d.get("model", ""))
    lamp_html = "".join(f'<div class="lamp {stt}">{icon(ic)}<span>{esc(lb)}</span></div>' for ic, stt, lb in lamps(d))
    sig = signed or {}
    stamp = ""
    if sig.get("signed_by"):
        stamp = (f'<div class="tp-stamp"><span>VERIFIED</span><b>{esc(sig["signed_by"])}</b><span>검증 컨설턴트 서명</span>'
                 + (f'<span>품질감사 · {esc(sig["audited_by"])}</span>' if sig.get("audited_by") else "") + "</div>")
    return (f'<div class="bpass"><div class="bp-l"><div class="bp-k">TRIPPICK · 여행 계획 검증서 · {esc(d["vid"])}</div>'
            f'<div class="bp-route"><div><b>{ds["dep"]}</b><small>SEOUL</small></div><span class="line">{icon("plane")}</span>'
            f'<div class="text-right"><b>{ds["arr"]}</b><small>{esc(ds["en"])}</small></div></div>'
            f'<div class="bp-dest">{esc(d["model"])} <span>{d["year"]}년 시즌</span></div>'
            f'<div class="bp-sub">{esc(d["seller"])} · 총 이동 {d["km"]:,}km · {esc(d.get("branch", ""))} 지점 담당</div>'
            f'<div class="bp-grid"><div><small>VERDICT</small><b style="color:{VCOLOR.get(vd.get("verdict"), "#fff")}">{esc(vd.get("label", "-"))}</b></div>'
            f'<div><small>FARE · 1인</small><b>{manwon(d["price"])}</b></div>{stamp}</div></div>'
            f'<div class="bp-g">{gauge(vd.get("score"), vd.get("verdict", ""))}<div class="bp-gl">검증 기준표 점수</div></div>'
            f'<div class="bp-r"><div class="bp-k mb-1">CHECK-IN NOTES</div>{lamp_html}</div></div>')


# ---------------------------------------------------------------- 근거 칩 · 검증서 본문
def ref_chip(rid: str, refs: dict, num: dict) -> str:
    r = refs.get(rid, {})
    n = num.setdefault(rid, len(num) + 1)
    tip = f"[{n}] {r.get('source', '')} · {r.get('title', '')} · {r.get('date', '')}\n{str(r.get('text', ''))[:240]}"
    return f"<span class='ref{' ext' if r.get('external') else ''}' title='{esc(tip)}'>{n}</span>"


def line_text(text: str, refs: dict, num: dict) -> str:
    ids = REF_RE.findall(text)
    return esc(REF_RE.sub("", text).strip()) + "".join(ref_chip(i, refs, num) for i in ids)


def fair_bar(f: dict, price: int) -> str:
    if not f or not f.get("fair"):
        return ""
    lo, hi = min(f["low"], price) * 0.94, max(f["high"], price) * 1.06

    def x(v):
        return (v - lo) / (hi - lo) * 100
    return (f"<div class='fair'><div class='fair-track'><i class='band' style='left:{x(f['low']):.1f}%;width:{x(f['high']) - x(f['low']):.1f}%'></i>"
            f"<i class='fairm' style='left:{x(f['fair']):.1f}%'></i><i class='pricem' style='left:{x(price):.1f}%'><b>판매가 {price:,}</b></i></div>"
            f"<div class='fair-lbl'><span>적정가 범위 {f['low']:,}~{f['high']:,}만 원</span><span>적정가 {f['fair']:,}만 원 · {f['gap_pct']:+.1f}%</span></div></div>")


def cost_stack(c: dict) -> str:
    items = [("할부 월 납입", c.get("loan"), "#2e6bd9"), ("여행자 보험(1인)", c.get("insurance"), "#6d4fe0"),
             ("현지 추가비용", c.get("fuel"), "#d97706"), ("운영수수료 포함분", c.get("tax"), "#0f9d63")]
    have = [(k, v, col) for k, v, col in items if v]
    total = sum(v for _, v, _ in have) or 1
    bar = "".join(f"<i style='width:{v / total * 100:.1f}%;background:{col}' title='{esc(k)} {v:,}원'></i>" for k, v, col in have)
    legend = "".join(f"<div><span class='sw' style='background:{col}'></span>{esc(k)}<b>{won(v) if v else '견적 없음'}</b></div>" for k, v, col in items)
    return (f"<div class='cost'><div class='cost-total'>예상 비용 합계 {total:,.0f}원<small>견적 받은 항목만 합산</small></div>"
            f"<div class='cost-bar'>{bar}</div><div class='cost-lg'>{legend}</div></div>")


SEC = [("summary", "검증 요약", "clipboard-check"), ("condition", "계약 전에 꼭 확인할 조건", "list-check"),
       ("state", "상품 상태 · 공급사 운영 감사", "file-shield"), ("history", "이력 · 여행 경보·운영 조치·안전", "triangle-exclamation"),
       ("price", "가격 · 적정가", "tags"), ("cost", "비용 · 제휴 견적", "wallet"), ("seller", "공급사 주장", "bullhorn"),
       ("fit", "나에게 맞는지", "heart"), ("ask", "공급사에게 물어볼 질문", "circle-question"), ("note", "컨설턴트 의견", "user-pen")]
OCR_KO = {"ocr_fast": "1차 OCR", "ocr_accurate": "2차 OCR", "needs_review": "판독 불가"}


def report(d: dict, refs: dict, meta: dict | None = None) -> str:
    if not d:
        return "<div class='tp-card text-center text-sub'>검증서가 없습니다</div>"
    num: dict = {}
    sec = d.get("sections", {})
    out = [bpass(d, meta or {})]
    vd = d.get("verdict") or {}
    if vd.get("items"):
        out.append("<div class='score-items'><span class='lbl'>점수 계산</span>" + "".join(
            f"<span class='si {'neg' if i['delta'] < 0 else 'pos'}'>{esc(i['label'])} <b>{i['delta']:+d}</b><small>{esc(i['article'])}</small></span>"
            for i in vd["items"]) + (f"<span class='si cap'>{esc(vd['capped'])}</span>" if vd.get("capped") else "") + "</div>")
    for key, title, ic in SEC:
        lines = sec.get(key) or []
        if not lines:
            continue
        body = ""
        if key == "state" and d.get("pages"):
            pg = "".join(f"<span class='pg {'bad' if not p['readable'] else 'acc' if p['method'] == 'ocr_accurate' else ''}' title='{esc(p['title'])}'>"
                         f"{p['page']}쪽 · {esc(OCR_KO.get(p['method'], p['method']))} {p['confidence']}</span>" for p in d["pages"])
            body += f"<div class='tp-muted'>감사일 {esc(d.get('inspected_at', ''))} · 스캔 페이지</div><div class='pgs'>{pg}</div>"
        if key == "price":
            body += fair_bar(d.get("fair"), d["price"])
        if key == "cost":
            body += cost_stack(d.get("costs") or {})
        body += "".join(f"<div class='ln {l['kind']}{' ext' if l.get('external') else ''}'>{line_text(l['text'], refs, num)}</div>" for l in lines)
        out.append(f"<div class='rsec {key}'><div class='rsec-t'>{icon(ic)}{title}</div>{body}</div>")
    out.append(f"<div class='disclaimer'>{esc(d.get('disclaimer', ''))} 숫자 칩에 마우스를 올리면 출처와 원문을 볼 수 있습니다. "
               "검증 기준표는 고객 공개 문서이며 점수는 사람도 AI 도 바꿀 수 없습니다.</div>")
    return "<div class='tp-report'>" + "".join(out) + "</div>"


def ref_table(refs: dict) -> str:
    rows = []
    for rid, r in refs.items():
        cls = {"public": pill("고객 공개", "green"), "external": pill("외부", "violet")}.get(r.get("class"), pill(r.get("class", ""), "red"))
        rel = pill(f"신뢰도 {r['reliability']}", "red" if r["reliability"] == "낮음" else "gray") if r.get("reliability") else ""
        rows.append([f"<code>{esc(rid)}</code>", f"{cls} {rel}",
                     f"{esc(r.get('source', ''))}<div class='tp-muted'>{esc(r.get('title', ''))} · {esc(r.get('date', ''))}</div>"])
    return table(["근거", "등급", "출처"], rows)


# ---------------------------------------------------------------- critic 체크리스트 · 진행 기록
CHECKS = [("근거 인용", {"REF_MISSING", "REF_UNKNOWN"}, "사실 문장마다 근거 번호"),
          ("검증 일치", {"VERDICT_MISMATCH"}, "머리말 검증·점수 = 검증 기준표 계산"),
          ("숫자 일치", {"NUM_MISMATCH"}, "판매가·이동거리 = 판매 정보"),
          ("고지 의무", {"DISCLOSURE"}, "위험·경보 미조치·재해 이력 빠짐없이"),
          ("공급사 주장", {"CONTRADICTION", "EXTERNAL_LABEL"}, "'공급사 주장' 표시 · 기록과 다르면 대조"),
          ("외부 경쟁가", {"LOW_RELIABILITY"}, "게시판 초특가 제외"),
          ("표현·원가", {"POLICY", "COST_WALL"}, "가격·안전 보장, 예약 재촉, 원가 노출 없음"),
          ("인젝션 흔적", {"INJECTION_TRACE"}, "공급사 설명 속 숨은 지시문 없음"),
          ("개인정보", {"PII"}, "연락처·계좌번호·여권번호 없음"),
          ("기록 확인", {"OCR_UNVERIFIED", "INSPECTION_EXPIRED"}, "판독 불가·감사 기한 경과는 사람이 확인")]


def checklist(issues: list[dict]) -> str:
    out = []
    for name, codes, desc in CHECKS:
        hit = [i for i in issues if i["code"] in codes]
        if not hit:
            out.append(f"<div class='check ok'><span class='i'>{icon('check')}</span><div><b>{name}</b><div>{desc}</div></div></div>")
            continue
        cls = "warn" if all(i["severity"] != "high" for i in hit) else "bad"
        msg = esc(hit[0]["message"]) + (f" 외 {len(hit) - 1}건" if len(hit) > 1 else "")
        out.append(f"<div class='check {cls}'><span class='i'>{icon('exclamation' if cls == 'warn' else 'xmark')}</span><div><b>{name}</b><div>{msg}</div></div></div>")
    return "".join(out)


STAGE_KO = {"plan": "계획", "judge": "검증 기준표", "writer": "작성", "critic": "검증", "appraiser": "컨설턴트", "audit": "품질감사", "edit": "컨설턴트 수정",
            "publish": "발행", "customer": "고객", "reserve": "예약", "decline": "보류", "archive": "반려"}


def timeline(history: list[dict]) -> str:
    return "<div class='tp-tl'>" + "".join(f"<div class='e'><b>{esc(STAGE_KO.get(h['stage'], h['stage']))}</b> · {esc(h['text'])}</div>"
                                           for h in history) + "</div>"


LINE = [("검증·작성", ("running",)), ("컨설턴트 서명", ("pending_appraiser",)), ("품질감사", ("pending_audit",)), ("발행", ("published",)),
        ("예약", ("reserved", "reserve_failed", "declined"))]


def stagebar(status: str, needs_audit: bool) -> str:
    """검증 진행 막대 — 지나온 단계는 청록, 지금 단계는 깜빡이는 코랄."""
    stages = [s for s in LINE if needs_audit or s[0] != "품질감사"]
    idx = -1 if status == "rejected" else next((i for i, (_, sts) in enumerate(stages) if status in sts), -1)
    def cls(i: int) -> str:
        if i < idx or (i == idx and status in SHOWN):
            return "ok"
        return "on" if (i == idx and status not in SHOWN) or (status == "published" and i == idx + 1) else ""
    cells = "".join(f"<div class='{cls(i)}'><i></i><span>{s[0]}</span></div>" for i, s in enumerate(stages))
    return f"<div class='tp-stagebar'>{cells}</div>"


# ---------------------------------------------------------------- 운영 콘솔 수치 부품
def kpi(label: str, value: str, sub: str = "", hl: bool = False) -> str:
    return (f"<div class='tp-kpi{' !border-coral/50 !bg-coral-soft' if hl else ''}'><span class='tp-kpi-label'>{esc(label)}</span>"
            f"<b class='tp-kpi-value{' !text-coral-dark' if hl else ''}'>{value}</b><span class='text-[.72rem] text-muted'>{esc(sub)}</span></div>")


def kpis(cells: list[str]) -> str:
    return f"<div class='tp-kpis'>{''.join(cells)}</div>"


def hbars(data: dict, fmt=lambda v: f"${v:.4f}") -> str:
    if not data:
        return "<div class='tp-muted'>기록 없음</div>"
    mx = max(data.values()) or 1
    return "".join(f"<div class='hbar'><span class='l'>{esc(k)}</span><span class='b'><i style='width:{v / mx * 100:.1f}%'></i></span>"
                   f"<span class='v'>{fmt(v)}</span></div>" for k, v in data.items())


# ---------------------------------------------------------------- 실행 트리 워터폴 · 워크플로우 도식
KIND_COLOR = {"chain": "#0b2545", "node": "#6d4fe0", "tool": "#2e6bd9", "llm": "#d97706", "a2a": "#0f9d63", "guard": "#f97316", "human": "#e11d48"}


def waterfall(tree: list[dict], limit: int = 80) -> str:
    rows = [r for r in tree if r["kind"] != "human"][:limit]
    if not rows:
        return "<div class='tp-muted'>추적 기록 없음</div>"
    total = max([(r["offset_ms"] + r["ms"]) for r in rows if r["depth"] > 0] or [1]) or 1
    out = ["<div class='wf'>"]
    for r in rows:
        left = r["offset_ms"] / total * 100
        width = min(max(r["ms"] / total * 100, .4), max(100 - left, .4))
        a, tag = r["attrs"], ""
        if r["kind"] == "llm":
            tag = f" · {a.get('model', '')} {a.get('tokens_in', '')}→{a.get('tokens_out', '')}tok"
        if a.get("denied"):
            tag = " · 거부"
        if r["kind"] == "a2a":
            tag = f" · {a.get('status', '')} · 시도 {a.get('attempts', '')}"
        if r["depth"] == 0:
            tag = " · 사람 결정 대기 포함"
        color = "#e11d48" if r["status"] == "error" or a.get("denied") else KIND_COLOR.get(r["kind"], "#98a2b3")
        out.append(f"<div class='row'><div class='nm' style='padding-left:{r['depth'] * 12}px' title='{esc(r['name'])}'>{esc(r['name'])}"
                   f"<span class='text-muted'>{esc(tag)}</span></div><div class='bar'><i style='left:{left:.2f}%;width:{width:.2f}%;background:{color}'></i></div>"
                   f"<div class='ms'>{r['ms']:.0f}ms</div></div>")
    legend = " ".join(f"<span class='tp-pill bg-white text-ink ring-1 ring-line'><i class='tp-dot' style='color:{c}'></i>{k}</span>"
                      for k, c in KIND_COLOR.items() if k != "human")
    return "".join(out) + f"</div><div class='mt-2 flex flex-wrap gap-1.5'>{legend}</div>"


GLABEL = {"plan": "plan", "inspector": "inspector", "historian": "historian", "appraiser": "appraiser", "partner": "partner ×동의(A2A)",
          "judge": "judge(규칙)", "writer": "writer", "critic": "critic", "sign": "컨설턴트 서명", "apply_edit": "컨설턴트 수정", "request_revision": "재작성 요청",
          "audit": "품질감사", "publish": "publish", "archive": "archive", "offer": "고객 결정", "reserve": "예약 saga", "decline": "보류"}
HITL = {"sign", "audit", "offer"}


def graph_dot(edges: list[dict], active: set[str] | None = None) -> str:
    """LangGraph 흐름도(Graphviz DOT) — 이 실행에서 돈 노드는 청록, 사람 결정(interrupt)은 코랄 테두리, 다른 회사 에이전트(A2A)는 초록."""
    active = active or set()
    nodes = []
    for n, label in GLABEL.items():
        fill = "#0e7490" if n in active else "#ffedd5" if n in HITL else "#e3f6ec" if n == "partner" else "#f2f6f9"
        nodes.append(f'"{n}" [label="{label}", fillcolor="{fill}", color="{"#f97316" if n in HITL else "#cbd8e4"}", '
                     f'fontcolor="{"#ffffff" if n in active else "#13293d"}", penwidth={2 if n in HITL else 1}];')
    lines = [f'"{e["from"]}" -> "{e["to"]}"{" [style=dashed]" if e.get("conditional") else ""};' for e in edges if e["from"] in GLABEL and e["to"] in GLABEL]
    return ('digraph G { rankdir=LR; bgcolor="transparent"; nodesep=0.25; ranksep=0.45; '
            'node [shape=box, style="rounded,filled", fontname="Pretendard", fontsize=11, height=0.36]; '
            'edge [color="#9fb3c4", arrowsize=0.6]; ' + " ".join(nodes + lines) + " }")
