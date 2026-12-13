"""TRIPPICK 브랜드 자산 생성기 — 로고·파비콘·챗 아바타.

심볼: 노란 마름모 '주의' 도로표지 안의 자동차 + 차선 점선 = "중고차를 살필 때 주의할 것을 짚어 준다".
같은 좌표(64 격자)로 SVG 와 PNG 를 함께 만들어 모양이 어긋나지 않게 한다.
실행: python ui/assets/make_brand.py
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).parent
YELLOW, INK, GREEN, WHITE = "#ffc72c", "#1b1f24", "#0b6b46", "#ffffff"

DIAMOND = [(32, 2), (62, 32), (32, 62), (2, 32)]
DIAMOND_IN = [(32, 6.5), (57.5, 32), (32, 57.5), (6.5, 32)]
BODY = [(16, 39), (16, 33.5), (19, 30.5), (24, 29.2), (28.3, 23.5), (39, 23.5), (44, 29.2), (48, 30.6), (49, 33.5), (49, 39)]
WIN_F = [(29.6, 25.4), (33, 25.4), (33, 29), (26.6, 29)]
WIN_R = [(35, 25.4), (38.4, 25.4), (41.6, 29), (35, 29)]
WHEELS = [(23, 39), (42, 39)]
DASHES = [(20, 45.5, 28, 47.5), (36, 45.5, 44, 47.5)]


def pts(p):
    return " ".join(f"{x},{y}" for x, y in p)


def mark_svg(size: int = 64) -> str:
    wheels = "".join(f'<circle cx="{x}" cy="{y}" r="4.2" fill="{INK}"/><circle cx="{x}" cy="{y}" r="1.6" fill="{YELLOW}"/>'
                     for x, y in WHEELS)
    dashes = "".join(f'<rect x="{a}" y="{b}" width="{c - a}" height="{d - b}" rx="1" fill="{INK}"/>' for a, b, c, d in DASHES)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="{size}" height="{size}">'
            f'<polygon points="{pts(DIAMOND)}" fill="{YELLOW}" stroke="{INK}" stroke-width="2.4" stroke-linejoin="round"/>'
            f'<polygon points="{pts(DIAMOND_IN)}" fill="none" stroke="{INK}" stroke-width="1.6" stroke-linejoin="round"/>'
            f'<polygon points="{pts(BODY)}" fill="{INK}" stroke="{INK}" stroke-width="1" stroke-linejoin="round"/>'
            f'<polygon points="{pts(WIN_F)}" fill="{YELLOW}"/><polygon points="{pts(WIN_R)}" fill="{YELLOW}"/>'
            f'{wheels}{dashes}</svg>')


def logo_svg() -> str:
    """가로형 로고: 고속도로 안내표지(녹색) 판 위에 심볼과 워드마크."""
    inner = mark_svg(64).replace('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">', "").replace("</svg>", "")
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 360 96" width="360" height="96">'
            f'<rect x="1" y="1" width="358" height="94" rx="14" fill="{GREEN}"/>'
            f'<rect x="6" y="6" width="348" height="84" rx="10" fill="none" stroke="{WHITE}" stroke-width="2.5"/>'
            f'<g transform="translate(16 16)">{inner}</g>'
            f'<text x="94" y="52" font-family="Pretendard, Segoe UI, sans-serif" font-size="38" font-weight="900" fill="{WHITE}" '
            f'letter-spacing="2">CAR<tspan fill="{YELLOW}">PICK</tspan></text>'
            f'<text x="96" y="76" font-family="Pretendard, Segoe UI, sans-serif" font-size="14" font-weight="700" fill="#d7efe3" '
            f'letter-spacing="1">검차 데스크 · RAG  →</text></svg>')


def mark_png(px: int, pad: float = 0.0) -> Image.Image:
    s = 8  # 슈퍼샘플링
    big = px * s
    img = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    k = big / (64 + 2 * pad)

    def t(p):
        return [((x + pad) * k, (y + pad) * k) for x, y in p]

    d.polygon(t(DIAMOND), fill=INK)
    shrink = [(32, 4.6), (59.4, 32), (32, 59.4), (4.6, 32)]
    d.polygon(t(shrink), fill=YELLOW)
    d.line(t(DIAMOND_IN + DIAMOND_IN[:1]), fill=INK, width=max(1, int(1.6 * k)), joint="curve")
    d.polygon(t(BODY), fill=INK)
    d.polygon(t(WIN_F), fill=YELLOW)
    d.polygon(t(WIN_R), fill=YELLOW)
    for x, y in WHEELS:
        for r, c in ((4.2, INK), (1.6, YELLOW)):
            (a, b), = t([(x - r, y - r)])
            (c2, d2), = t([(x + r, y + r)])
            d.ellipse([a, b, c2, d2], fill=c)
    for a, b, c, e in DASHES:
        (x1, y1), (x2, y2) = t([(a, b), (c, e)])
        d.rounded_rectangle([x1, y1, x2, y2], radius=k, fill=INK)
    return img.resize((px, px), Image.LANCZOS)


def avatar_png(px: int, bg: str, mark: bool) -> Image.Image:
    img = Image.new("RGBA", (px, px), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, px - 1, px - 1], radius=px // 5, fill=bg)
    if mark:
        m = mark_png(int(px * 0.86))
        img.alpha_composite(m, ((px - m.width) // 2, (px - m.height) // 2))
    return img


if __name__ == "__main__":
    (OUT / "mark.svg").write_text(mark_svg(), encoding="utf-8")
    (OUT / "logo.svg").write_text(logo_svg(), encoding="utf-8")
    mark_png(64).save(OUT / "favicon.png")
    mark_png(180, pad=6).save(OUT / "apple-touch-icon.png")
    mark_png(32).save(OUT / "favicon-32.png")
    avatar_png(96, "#1b1f24", True).save(OUT / "avatar_bot.png")
    print("ok:", sorted(p.name for p in OUT.iterdir() if p.suffix in (".svg", ".png")))
