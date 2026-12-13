"""TRIPPICK 화면 부품 — HTML·SVG 조각을 만든다. 모든 동적 텍스트는 html.escape 를 거친다(OWASP LLM05).

- dest_art(): 패키지 사진 대신 쓰는 여행지 일러스트(세그먼트별 풍경 — 해변·도시·산악)
- hero_art(): 랜딩 히어로의 하늘(구름·비행 경로·종이비행기)
- bpass(): 검증서 머리의 탑승권 — 점수 게이지 + 여행 주의등(경보·위험·재해·감사·계약·가격·적합도)
- report(): 여행 계획 검증서 본문(고객 화면·컨설턴트 미리보기 공용). 근거 번호는 칩, 마우스를 올리면 출처·원문
- checklist() · timeline() · stagebar() · graph_svg(): 검증 라인 콘솔
"""
from __future__ import annotations

import base64
import datetime as dt
import html
import math
import re
from pathlib import Path

ASSETS = Path(__file__).resolve().parent / "assets"
WEEK = "월화수목금토일"
REF_RE = re.compile(r"\s*\[([A-Z]{2,}[\w\-#]*)\]")
AV_COLORS = ["#0e7490", "#f97316", "#7a5af8", "#12b76a", "#f79009", "#2e6bd9", "#e4478a", "#475467"]
VCOLOR = {"추천": "#34d399", "조건부": "#fbbf24", "비추천": "#fb7185", "검증 불가": "#98a2b3"}
VTONE = {"추천": "green", "조건부": "amber", "비추천": "red"}


def esc(s) -> str:
    return html.escape(str(s if s is not None else ""), quote=True)


def mark_img(size: int = 34) -> str:
    b = base64.b64encode((ASSETS / "mark.svg").read_bytes()).decode()
    return f"<img src='data:image/svg+xml;base64,{b}' width='{size}' height='{size}' style='border-radius:{int(size/4)}px'/>"


def avatar(name: str, size: int = 34, color: str | None = None) -> str:
    c = color or AV_COLORS[sum(map(ord, name)) % len(AV_COLORS)]
    return f"<span class='av' style='width:{size}px;height:{size}px;background:{c};font-size:{int(size * .4)}px'>{esc(name[-2:])}</span>"


def pill(text: str, tone: str = "gray", dot: bool = False) -> str:
    return f"<span class='pill {tone}'>{'<i class=dot></i>' if dot else ''}{esc(text)}</span>"


def tcode(vid: str, small: bool = False) -> str:
    return f"<span class='tcode{' sm' if small else ''}'>{esc(vid)}</span>"


def kdate(d: str | dt.date, wd: bool = True) -> str:
    x = dt.date.fromisoformat(str(d)[:10]) if not isinstance(d, dt.date) else d
    return f"{x.year}.{x.month:02d}.{x.day:02d}" + (f" ({WEEK[x.weekday()]})" if wd else "")


def manwon(v) -> str:
    return f"{v:,.0f}만 원" if v is not None else "-"


def won(v) -> str:
    return f"{v:,.0f}원" if v is not None else "-"


def verdict_pill(v: dict | str | None, score=None) -> str:
    if isinstance(v, dict):
        score, v = v.get("score"), v.get("verdict")
    if not v:
        return pill("검증 전", "gray")
    label = {"추천": "여행 추천", "조건부": "조건부 추천", "비추천": "여행 비추천"}.get(v, v)
    return pill(f"{label}{f' {score}점' if score is not None else ''}", VTONE.get(v, "gray"), True)


# ---------------------------------------------------------------- 아이콘 (24×24, stroke)
def icon(name: str, color: str = "currentColor", size: int = 18) -> str:
    d = {"plane": "M2 16l20-9-9 20-2-8z M13 19l9-12",
         "shield": "M12 2l8 3v6c0 5-3.5 9.5-8 11-4.5-1.5-8-6-8-11V5z M8.5 12l2.5 2.5 4.5-5",
         "users": "M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8z M2 21c0-3.9 3.1-7 7-7s7 3.1 7 7 M16 11a3.5 3.5 0 1 0-1.5-6.7 M22 21c0-3.4-2.4-6.2-5.6-6.9",
         "doc": "M6 2h8l4 4v16H6z M14 2v4h4 M9 12h6 M9 16h6",
         "search": "M10.5 18a7.5 7.5 0 1 0 0-15 7.5 7.5 0 0 0 0 15z M21 21l-5-5",
         "chat": "M21 12a8 8 0 0 1-8 8c-1.5 0-3-.4-4.2-1.1L3 20l1.2-5.1A8 8 0 1 1 21 12z",
         "pin": "M12 21s-7-6.2-7-11a7 7 0 0 1 14 0c0 4.8-7 11-7 11z M12 12.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5z",
         "compass": "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z M15.5 8.5l-2 5-5 2 2-5z",
         "cal": "M4 5h16v16H4z M4 9h16 M8 3v4 M16 3v4",
         "wallet": "M3 7h15a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z M3 7V6a2 2 0 0 1 2-2h11 M16 13.5h.01",
         "alert": "M12 3l10 18H2z M12 10v5 M12 18.5h.01",
         "check": "M4 12.5l5 5L20 6.5",
         "spark": "M12 2v5 M12 17v5 M2 12h5 M17 12h5 M5 5l3.5 3.5 M15.5 15.5L19 19 M19 5l-3.5 3.5 M8.5 15.5L5 19",
         "eye": "M2 12s3.5-6.5 10-6.5S22 12 22 12s-3.5 6.5-10 6.5S2 12 2 12z M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z",
         "lock": "M5 11h14v10H5z M8 11V7a4 4 0 0 1 8 0v4",
         "handshake": "M2 12l4-5 5 2 2-2 4 1 5 4-4 5-3-1-2 2-4-2-3 1z",
         }[name]
    return (f"<svg viewBox='0 0 24 24' width='{size}' height='{size}' fill='none' stroke='{color}' stroke-width='1.9' "
            f"stroke-linecap='round' stroke-linejoin='round'><path d='{d}'/></svg>")


# ---------------------------------------------------------------- 여행지 일러스트 (세그먼트별 풍경)
def _shade(hexs: str, f: float) -> str:
    """hex 색을 f 만큼 어둡게(1보다 작으면 밝게)."""
    h = hexs.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    if f >= 1:
        r, g, b = (min(255, int(c + (255 - c) * (f - 1))) for c in (r, g, b))
    else:
        r, g, b = (int(c * f) for c in (r, g, b))
    return f"#{r:02x}{g:02x}{b:02x}"


def dest_art(segment: str, color: str, width: int = 400) -> str:
    """여행지 풍경 일러스트. 해변/도시/자연 3종 배경 + 패키지 고유색 액센트."""
    h = int(width * 150 / 400)
    ac = color if color.startswith("#") else "#0ea5e9"
    ac_d, ac_l = _shade(ac, 0.72), _shade(ac, 1.45)
    sky = f"<rect width='400' height='150' fill='url(#gsky{ac[1:] if ac.startswith('#') else 'x'}{segment.count('·')})'/>"
    gid = f"g{abs(hash((segment, ac))) % 99999}"
    defs = (f"<defs><linearGradient id='{gid}' x1='0' y1='0' x2='0' y2='1'>"
            f"<stop offset='0' stop-color='#bfe6f5'/><stop offset='.55' stop-color='#e6f4fa'/><stop offset='1' stop-color='#fdf3e0'/></linearGradient></defs>")
    sky = f"<rect width='400' height='150' fill='url(#{gid})'/>"
    sun = f"<circle cx='326' cy='40' r='19' fill='#fcd9a0'/><circle cx='326' cy='40' r='13' fill='#fdba74'/>"
    if "자연" in segment or "기차" in segment:
        scene = (f"<path d='M0 118 L92 44 L150 96 L210 30 L310 110 L400 66 L400 150 L0 150 Z' fill='{ac_d}'/>"
                 f"<path d='M176 62 L210 30 L244 66 L228 62 L210 44 L192 64 Z' fill='#ffffff' opacity='.85'/>"
                 f"<path d='M0 118 L92 44 L118 72 L64 150 L0 150 Z' fill='{ac}' opacity='.9'/>"
                 f"<path d='M0 132 Q120 122 240 130 T400 126 L400 150 L0 150 Z' fill='{_shade(ac, 0.5)}'/>"
                 f"<rect x='60' y='122' width='280' height='4' rx='2' fill='#33475c' opacity='.55'/>"
                 f"<g><rect x='150' y='106' width='46' height='15' rx='5' fill='#0f2437'/>"
                 f"<rect x='200' y='106' width='40' height='15' rx='5' fill='#0f2437' opacity='.85'/>"
                 f"<rect x='155' y='109' width='9' height='5' rx='1.5' fill='#bae6fd'/><rect x='168' y='109' width='9' height='5' rx='1.5' fill='#bae6fd'/>"
                 f"<rect x='205' y='109' width='9' height='5' rx='1.5' fill='#bae6fd'/><rect x='218' y='109' width='9' height='5' rx='1.5' fill='#bae6fd'/></g>")
    elif "해변" in segment or "휴양" in segment:
        scene = (f"<path d='M0 96 Q100 88 200 96 T400 94 L400 150 L0 150 Z' fill='{ac_l}'/>"
                 f"<path d='M0 110 Q100 102 200 110 T400 108 L400 150 L0 150 Z' fill='{ac}'/>"
                 f"<path d='M0 124 Q120 117 240 124 T400 122 L400 150 L0 150 Z' fill='{ac_d}'/>"
                 f"<path d='M0 138 Q200 132 400 138 L400 150 L0 150 Z' fill='#f7e8c8'/>"
                 f"<path d='M64 138 Q66 108 58 96' stroke='#8a5a33' stroke-width='5' fill='none' stroke-linecap='round'/>"
                 f"<path d='M58 96 Q44 88 34 96 M58 96 Q52 80 40 78 M58 96 Q66 80 78 82 M58 96 Q76 88 84 96' stroke='#2f9e63' stroke-width='5' fill='none' stroke-linecap='round'/>")
    else:   # 도시 계열
        rnd = (len(segment) * 37) % 20
        buildings = []
        x = 8
        hs = [62, 88, 54, 98, 70, 82, 58, 92]
        for i, hh in enumerate(hs):
            w = 34 + (i * 13 + rnd) % 22
            top = 132 - hh
            buildings.append(f"<rect x='{x}' y='{top}' width='{w}' height='{hh}' rx='3' fill='{_shade(ac, 0.5 + (i % 3) * 0.14)}'/>")
            for wy in range(int(top) + 8, 126, 14):
                for wx in range(x + 5, x + w - 6, 11):
                    if (wx * wy + i) % 3:
                        buildings.append(f"<rect x='{wx}' y='{wy}' width='5' height='6' rx='1' fill='#fde9b8' opacity='.9'/>")
            x += w + 8
        scene = ("".join(buildings)
                 + f"<path d='M0 132 L400 132 L400 150 L0 150 Z' fill='{_shade(ac, 0.4)}'/>"
                 + f"<rect x='0' y='140' width='400' height='10' fill='#fdf3e0'/>")
    return (f"<svg viewBox='0 0 400 150' width='{width}' height='{h}' preserveAspectRatio='xMidYMid slice' xmlns='http://www.w3.org/2000/svg'>"
            f"{defs}{sky}{sun}{scene}</svg>")


def hero_art() -> str:
    """랜딩 히어로의 하늘 — 구름·비행 경로·종이비행기(SVG)."""
    cloud = lambda x, y, s, o: (f"<g transform='translate({x},{y}) scale({s})' opacity='{o}' fill='#ffffff'>"
                                "<ellipse cx='0' cy='0' rx='34' ry='13'/><ellipse cx='-20' cy='4' rx='20' ry='9'/><ellipse cx='18' cy='5' rx='22' ry='10'/></g>")
    return (f"<svg viewBox='0 0 1200 520' preserveAspectRatio='xMidYMid slice' style='position:absolute;inset:0;width:100%;height:100%'>"
            f"{cloud(180, 90, 1.5, .16)}{cloud(760, 60, 2.1, .13)}{cloud(1050, 150, 1.3, .15)}{cloud(420, 180, 1.1, .1)}"
            f"<path d='M-40 430 Q300 300 640 260 T1260 60' fill='none' stroke='rgba(255,255,255,.5)' stroke-width='2.5' stroke-dasharray='2 14' stroke-linecap='round'/>"
            f"<g transform='translate(640,262) rotate(-8)' opacity='.95'>"
            f"<path d='M0 0 L52 12 L10 20 L4 38 L-4 36 L-2 18 L-30 8 Z' fill='#ffffff' transform='scale(1.35) translate(8,-12)'/></g>"
            f"<circle cx='640' cy='262' r='5' fill='#fdba74'/></svg>")


# ---------------------------------------------------------------- 탑승권: 점수 게이지 + 여행 주의등
LAMP_ICONS = {
    "alert": "M5 9h2V7h6v2h3l2 2h2v5h-2l-2 2h-3v2H8v-2H5l-1-2v-3z",
    "risk": "M5 12l2-6h10l2 6v6h-2v2h-3v-2H10v2H7v-2H5z M8 12h8l-1-4H9z",
    "disaster": "M12 3c3 4.2 6 7.3 6 11a6 6 0 0 1-12 0c0-3.7 3-6.8 6-11z",
    "audit": "M6 3h8l4 4v14H6z M14 3v4h4 M9 12h6 M9 16h6",
    "contract": "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8z M4 21c0-4 3.6-7 8-7s8 3 8 7",
    "price": "M3 12l9-9h8v8l-9 9z M16 8.5a1.5 1.5 0 1 0 0-.1",
    "fit": "M12 21s-7-4.5-9-9.5C1.6 7.6 4.3 4 8 4c1.8 0 3.2 1 4 2.3C12.8 5 14.2 4 16 4c3.7 0 6.4 3.6 5 7.5-2 5-9 9.5-9 9.5z",
}


def lamps(d: dict) -> list[tuple[str, str, str]]:
    """(아이콘, 상태 off/amber/red/green, 라벨) — 검증서 데이터에서 주의등을 켠다."""
    f = d.get("facts") or {}
    acc = d.get("accident", "정상")
    out = [("alert", "amber" if f.get("pending_recalls") else "off", f"여행 경보 {len(f.get('pending_recalls') or [])}건 미조치" if f.get("pending_recalls") else "여행 경보 이상 없음"),
           ("risk", "red" if "중대" in acc else "amber" if acc != "정상" or f.get("repaired") else "off",
            acc + (f" · 일정 조정 {f.get('repaired')}곳" if f.get("repaired") else "")),
           ("disaster", "red" if f.get("flood") or f.get("total_loss") else "off", "자연재해·입국제한 이력" if f.get("flood") else "자연재해 이력 없음"),
           ("audit", "amber" if f.get("review_pages") or f.get("inspection_expired") else "off",
            "감사서 판독 불가" if f.get("review_pages") else "감사 기한 경과" if f.get("inspection_expired") else "감사 보고서 정상"),
           ("contract", "amber" if (f.get("owners") or 1) >= 3 or f.get("rental") else "off",
            "제휴 공급사 상품" if f.get("rental") else f"공급 계약 변경 {f.get('owners') or 1}회"),
           ("price", {"저렴": "green", "다소 높음": "amber", "높음": "red"}.get((d.get("fair") or {}).get("band"), "off"),
            f"가격 {(d.get('fair') or {}).get('band', '-')}"),
           ("fit", "amber" if (d.get("fit") or {}).get("notes") else "green", "나에게 " + ("주의" if (d.get("fit") or {}).get("notes") else "맞음"))]
    return out


def gauge(score, verdict: str, size: int = 210) -> str:
    cx, cy, r = 130, 128, 104

    def pt(t: float, rr: float = r) -> tuple[float, float]:
        a = math.pi * (1 - t)
        return cx + rr * math.cos(a), cy - rr * math.sin(a)

    def arc(t0: float, t1: float, color: str, w: float = 16, op: float = 1.0) -> str:
        (x0, y0), (x1, y1) = pt(t0), pt(t1)
        return f"<path d='M{x0:.1f} {y0:.1f} A{r} {r} 0 0 1 {x1:.1f} {y1:.1f}' fill='none' stroke='{color}' stroke-width='{w}' opacity='{op}'/>"

    t = (score or 0) / 100
    ticks = "".join(f"<line x1='{pt(i / 10, r - 20)[0]:.1f}' y1='{pt(i / 10, r - 20)[1]:.1f}' x2='{pt(i / 10, r - 28)[0]:.1f}' "
                    f"y2='{pt(i / 10, r - 28)[1]:.1f}' stroke='#7fa6b8' stroke-width='2'/>" for i in range(11))
    nx, ny = pt(t, r - 14)
    col = VCOLOR.get(verdict, "#98a2b3")
    return (f"<svg viewBox='0 0 260 150' width='{size}'>{arc(0, .6, '#fb7185', 16, .32)}{arc(.6, .8, '#fbbf24', 16, .32)}{arc(.8, 1, '#34d399', 16, .32)}"
            f"{arc(0, max(t, .001), col, 6)}{ticks}"
            f"<line x1='{cx}' y1='{cy}' x2='{nx:.1f}' y2='{ny:.1f}' stroke='#fff' stroke-width='3.5' stroke-linecap='round'/>"
            f"<circle cx='{cx}' cy='{cy}' r='9' fill='#fff'/><circle cx='{cx}' cy='{cy}' r='4' fill='{col}'/>"
            f"<text x='{cx}' y='{cy - 34}' text-anchor='middle' font-size='42' font-weight='900' fill='#fff' font-family='Pretendard'>"
            f"{'-' if score is None else score}</text>"
            f"<text x='22' y='146' font-size='11' fill='#7fa6b8'>0</text><text x='122' y='22' font-size='11' fill='#7fa6b8'>50</text>"
            f"<text x='226' y='146' font-size='11' fill='#7fa6b8'>100</text></svg>")


def bpass(d: dict, signed: dict | None = None) -> str:
    """검증서 머리 — 탑승권. 왼쪽: 노선·상품 / 가운데: 점수 게이지 / 오른쪽: 주의등 + 여권 스탬프."""
    vd = d.get("verdict") or {}
    lamp_html = "".join(f"<div class='lamp {st}'><svg viewBox='0 0 24 24' fill='currentColor'><path d='{LAMP_ICONS[ic]}'/></svg><span>{esc(lb)}</span></div>"
                        for ic, st, lb in lamps(d))
    sig = signed or {}
    stamp = ""
    if sig.get("signed_by"):
        stamp = (f"<div class='stamp'>검증 컨설턴트 서명<br><b style='font-size:13px'>{esc(sig['signed_by'])}</b>"
                 + (f"<br>품질감사 · {esc(sig['audited_by'])}" if sig.get("audited_by") else "") + "</div>")
    dep, arr = "ICN", (d.get("model") or "")[:3].upper()
    return (f"<div class='bpass'><div class='bp-l'><div class='bp-k'>TRIPPICK 여행 계획 검증서 · {esc(d['vid'])}</div>"
            f"<div class='bp-route'><span class='ap'>{dep}</span><span class='line'>{icon('plane', '#fff', 20)}</span><span class='ap'>{esc(arr)}</span></div>"
            f"<div class='bp-dest'>{esc(d['model'])} <span style='font-size:14px;color:#bfe0ec'>{d['year']}년 시즌</span></div>"
            f"<div class='bp-sub'>{esc(d['seller'])} · 총 이동 {d['km']:,}km · {esc(d.get('branch', ''))} 지점 담당</div>"
            f"<div class='bp-verdict' style='color:{VCOLOR.get(vd.get('verdict'), '#fff')}'>{esc(vd.get('label', ''))}</div>"
            f"<div class='bp-price'>1인 {manwon(d['price'])}</div>{stamp}</div>"
            f"<div class='bp-g'>{gauge(vd.get('score'), vd.get('verdict', ''))}<div class='bp-gl'>검증 기준표 점수</div></div>"
            f"<div class='bp-r'>{lamp_html}</div></div>")


# ---------------------------------------------------------------- 근거 칩 · 검증서 본문
def ref_chip(rid: str, refs: dict, num: dict) -> str:
    r = refs.get(rid, {})
    n = num.setdefault(rid, len(num) + 1)
    cls = "ext" if r.get("external") else ""
    tip = f"[{n}] {r.get('source', '')} · {r.get('title', '')} · {r.get('date', '')}\n{str(r.get('text', ''))[:240]}"
    return f"<span class='ref {cls}' title='{esc(tip)}'>{n}</span>"


def line_text(text: str, refs: dict, num: dict) -> str:
    ids = REF_RE.findall(text)
    return esc(REF_RE.sub("", text).strip()) + "".join(ref_chip(i, refs, num) for i in ids)


def fair_bar(f: dict, price: int) -> str:
    if not f or not f.get("fair"):
        return ""
    lo, hi = min(f["low"], price) * 0.94, max(f["high"], price) * 1.06
    x = lambda v: (v - lo) / (hi - lo) * 100
    return (f"<div class='fair'><div class='fair-track'><i class='band' style='left:{x(f['low']):.1f}%;width:{x(f['high']) - x(f['low']):.1f}%'></i>"
            f"<i class='fairm' style='left:{x(f['fair']):.1f}%'></i><i class='pricem' style='left:{x(price):.1f}%'><b>판매가 {price:,}</b></i></div>"
            f"<div class='fair-lbl'><span>적정가 범위 {f['low']:,}~{f['high']:,}만 원</span><span>적정가 {f['fair']:,}만 원 · {f['gap_pct']:+.1f}%</span></div></div>")


def cost_stack(c: dict) -> str:
    items = [("할부 월 납입", c.get("loan"), "#2e6bd9"), ("여행자 보험(1인)", c.get("insurance"), "#7a5af8"),
             ("현지 추가비용", c.get("fuel"), "#f79009"), ("운영수수료 포함분", c.get("tax"), "#12b76a")]
    have = [(k, v, col) for k, v, col in items if v]
    total = sum(v for _, v, _ in have) or 1
    bar = "".join(f"<i style='width:{v / total * 100:.1f}%;background:{col}' title='{esc(k)} {v:,}원'></i>" for k, v, col in have)
    legend = "".join(f"<div><span class='sw' style='background:{col}'></span>{esc(k)}<b>{won(v) if v else '견적 없음'}</b></div>" for k, v, col in items)
    return f"<div class='cost'><div class='cost-total'>예상 비용 합계 {total:,.0f}원<small>견적 받은 항목만 합산</small></div><div class='cost-bar'>{bar}</div><div class='cost-lg'>{legend}</div></div>"


SEC = [("summary", "검증 요약"), ("condition", "계약 전에 꼭 확인할 조건"), ("state", "상품 상태 · 공급사 운영 감사"), ("history", "이력 · 여행 경보·운영 조치·안전"),
       ("price", "가격 · 적정가"), ("cost", "비용 · 제휴 견적"), ("seller", "공급사 주장"), ("fit", "나에게 맞는지"), ("ask", "공급사에게 물어볼 질문"),
       ("note", "컨설턴트 의견")]


def report(d: dict, refs: dict, meta: dict | None = None) -> str:
    if not d:
        return "<div class='card empty'>검증서가 없습니다</div>"
    meta = meta or {}
    num: dict = {}
    sec = d.get("sections", {})
    out = [bpass(d, meta)]
    vd = d.get("verdict") or {}
    if vd.get("items"):
        out.append("<div class='score-items'>" + "".join(
            f"<span class='si {'neg' if i['delta'] < 0 else 'pos'}'>{esc(i['label'])} <b>{i['delta']:+d}</b><small>{esc(i['article'])}</small></span>"
            for i in vd["items"]) + (f"<span class='si cap'>{esc(vd['capped'])}</span>" if vd.get("capped") else "") + "</div>")
    for key, title in SEC:
        lines = sec.get(key) or []
        if not lines:
            continue
        body = ""
        if key == "state" and d.get("pages"):
            pg = "".join(f"<span class='pg {'bad' if not p['readable'] else 'acc' if p['method'] == 'ocr_accurate' else ''}' title='{esc(p['title'])}'>"
                         f"{p['page']}쪽 · {esc({'ocr_fast': '1차 OCR', 'ocr_accurate': '2차 OCR', 'needs_review': '판독 불가'}.get(p['method'], p['method']))}"
                         f" {p['confidence']}</span>" for p in d["pages"])
            body += f"<div class='muted'>감사일 {esc(d.get('inspected_at', ''))} · 스캔 페이지</div><div class='pgs'>{pg}</div>"
            body += "".join(f"<div class='ln {l['kind']}'>{line_text(l['text'], refs, num)}</div>" for l in lines)
        else:
            if key == "price":
                body += fair_bar(d.get("fair"), d["price"])
            if key == "cost":
                body += cost_stack(d.get("costs") or {})
            body += "".join(f"<div class='ln {l['kind']}{' ext' if l.get('external') else ''}'>{line_text(l['text'], refs, num)}</div>" for l in lines)
        out.append(f"<div class='rsec {key}'><div class='rsec-t'>{title}</div>{body}</div>")
    out.append(f"<div class='disclaimer'>{esc(d.get('disclaimer', ''))} 숫자 칩에 마우스를 올리면 출처와 원문을 볼 수 있습니다. "
               f"검증 기준표는 고객 공개 문서이며 점수는 사람도 AI 도 바꿀 수 없습니다.</div>")
    return "<div class='report'>" + "".join(out) + "</div>"


def ref_table(refs: dict) -> str:
    rows = []
    for rid, r in refs.items():
        cls = {"public": pill("고객 공개", "green"), "external": pill("외부", "violet")}.get(r.get("class"), pill(r.get("class", ""), "red"))
        rel = pill(f"신뢰도 {r['reliability']}", "red" if r["reliability"] == "낮음" else "gray") if r.get("reliability") else ""
        rows.append(f"<tr><td><code>{esc(rid)}</code></td><td>{cls} {rel}</td><td>{esc(r.get('source', ''))}<br>"
                    f"<span class='muted'>{esc(r.get('title', ''))} · {esc(r.get('date', ''))}</span></td></tr>")
    return "<table class='tbl'><tr><th>근거</th><th>등급</th><th>출처</th></tr>" + "".join(rows) + "</table>"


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
            out.append(f"<div class='check ok'><span class='i'>✓</span><div><b>{name}</b><div>{desc}</div></div></div>")
        else:
            cls = "warn" if all(i["severity"] != "high" for i in hit) else "bad"
            msg = esc(hit[0]["message"]) + (f" 외 {len(hit) - 1}건" if len(hit) > 1 else "")
            out.append(f"<div class='check {cls}'><span class='i'>{'!' if cls == 'warn' else '×'}</span><div><b>{name}</b><div>{msg}</div></div></div>")
    return "".join(out)


STAGE_KO = {"plan": "계획", "judge": "검증 기준표", "writer": "작성", "critic": "검증", "appraiser": "컨설턴트", "audit": "품질감사", "edit": "컨설턴트 수정",
            "publish": "발행", "customer": "고객", "reserve": "예약", "decline": "보류", "archive": "반려"}


def timeline(history: list[dict]) -> str:
    return "<div class='tl'>" + "".join(f"<div class='e {esc(h['stage'])}'><b>{STAGE_KO.get(h['stage'], h['stage'])}</b> · {esc(h['text'])}</div>"
                                        for h in history) + "</div>"


LINE = [("검증·작성", ("running",)), ("컨설턴트 서명", ("pending_appraiser",)), ("품질감사", ("pending_audit",)), ("발행", ("published",)),
        ("예약", ("reserved", "reserve_failed", "declined"))]


def stagebar(status: str, needs_audit: bool) -> str:
    stages = [s for s in LINE if needs_audit or s[0] != "품질감사"]
    idx = next((i for i, (_, sts) in enumerate(stages) if status in sts), -1)
    if status == "rejected":
        idx = -1
    bars = "".join(f"<div class='{'ok' if i < idx else 'on' if i == idx else ''}'></div>" for i in range(len(stages)))
    labels = "".join(f"<span style='flex:1;text-align:center'>{s[0]}</span>" for s in stages)
    return f"<div class='stagebar'>{bars}</div><div style='display:flex;font-size:10px;color:var(--sub)'>{labels}</div>"


STATUS_TONE = {"running": "sky", "pending_appraiser": "amber", "pending_audit": "violet", "published": "green", "reserved": "teal",
               "reserve_failed": "red", "declined": "gray", "rejected": "red", "failed": "red"}


# ---------------------------------------------------------------- 실행 트리 워터폴 · 워크플로우 도식
KIND_COLOR = {"chain": "#0f2437", "node": "#7a5af8", "tool": "#2e6bd9", "llm": "#f79009", "a2a": "#12b76a", "guard": "#fb923c", "human": "#f04438"}


def waterfall(tree: list[dict], limit: int = 80) -> str:
    if not tree:
        return "<div class='muted'>추적 기록 없음</div>"
    rows = [r for r in tree if r["kind"] != "human"][:limit]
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
        nm = f"{'&nbsp;' * 3 * r['depth']}{esc(r['name'])}<span class='muted'>{esc(tag)}</span>"
        color = "#f04438" if r["status"] == "error" or a.get("denied") else KIND_COLOR.get(r["kind"], "#98a2b3")
        out.append(f"<div class='row'><div class='nm' title='{esc(r['name'])}'>{nm}</div><div class='bar'><i style='left:{left:.2f}%;width:{width:.2f}%;"
                   f"background:{color}'></i></div><div class='ms'>{r['ms']:.0f}ms</div></div>")
    legend = " ".join(f"<span class='pill outline'><i class='dot' style='color:{c}'></i>{k}</span>" for k, c in KIND_COLOR.items() if k != "human")
    return "".join(out) + f"</div><div style='margin-top:8px'>{legend}</div>"


POS = {"plan": (60, 130), "inspector": (200, 40), "historian": (200, 100), "appraiser": (200, 160), "partner": (200, 220), "judge": (330, 130),
       "writer": (450, 130), "critic": (570, 130), "sign": (690, 130), "apply_edit": (630, 230), "request_revision": (510, 230),
       "audit": (810, 60), "publish": (810, 130), "archive": (810, 220), "offer": (930, 130), "reserve": (1050, 80), "decline": (1050, 180)}
GLABEL = {"plan": "plan", "inspector": "inspector", "historian": "historian", "appraiser": "appraiser", "partner": "partner ×동의(A2A)",
          "judge": "judge(규칙)", "writer": "writer", "critic": "critic", "sign": "컨설턴트 서명", "apply_edit": "컨설턴트 수정", "request_revision": "재작성 요청",
          "audit": "품질감사", "publish": "publish", "archive": "archive", "offer": "고객 결정", "reserve": "예약 saga", "decline": "보류"}
HITL = {"sign", "audit", "offer"}


def graph_svg(edges: list[dict], active: set[str] | None = None) -> str:
    active = active or set()
    parts = ["<svg viewBox='0 0 1110 260' width='100%' style='background:#fff;border:1px solid #e2e9f0;border-radius:14px'>",
             "<defs><marker id='ar' viewBox='0 0 10 10' refX='9' refY='5' markerWidth='6' markerHeight='6' orient='auto'>"
             "<path d='M0 0L10 5L0 10z' fill='#8ba0b3'/></marker></defs>"]
    for e in edges:
        a, b = e["from"], e["to"]
        if a not in POS or b not in POS:
            continue
        (x1, y1), (x2, y2) = POS[a], POS[b]
        dash = "stroke-dasharray='4 3'" if e.get("conditional") else ""
        parts.append(f"<line x1='{x1 + 50}' y1='{y1}' x2='{x2 - 52}' y2='{y2}' stroke='#c9d6e2' stroke-width='1.4' {dash} marker-end='url(#ar)'/>")
    for n, (x, y) in POS.items():
        fill = "#0e7490" if n in active else ("#ffedd5" if n in HITL else "#e7f8ef" if n == "partner" else "#f2f6f9")
        txt = "#fff" if n in active else "#0f2437"
        parts.append(f"<rect x='{x - 52}' y='{y - 16}' width='104' height='32' rx='10' fill='{fill}' stroke='{'#f97316' if n in HITL else '#cbd8e4'}'/>"
                     f"<text x='{x}' y='{y + 4}' text-anchor='middle' font-size='11.5' font-weight='700' fill='{txt}'>{esc(GLABEL[n])}</text>")
    parts.append("<text x='14' y='252' font-size='11' fill='#5d7286'>점선 = 조건 분기 · 코랄 테두리 = 사람 결정(interrupt) · 초록 = 다른 회사 에이전트(A2A) · "
                 "파랑 = 이 실행에서 돈 노드</text></svg>")
    return "".join(parts)


def kpi(label: str, value: str, sub: str = "", hl: bool = False) -> str:
    return f"<div class='kpi{' hl' if hl else ''}'><small>{esc(label)}</small><b>{value}</b><div class='sub2'>{esc(sub)}</div></div>"


def hbars(data: dict, fmt=lambda v: f"${v:.4f}") -> str:
    if not data:
        return "<div class='muted'>기록 없음</div>"
    mx = max(data.values()) or 1
    return "".join(f"<div class='hbar'><span class='l'>{esc(k)}</span><span class='b'><i style='width:{v / mx * 100:.1f}%'></i></span>"
                   f"<span class='v'>{fmt(v)}</span></div>" for k, v in data.items())
