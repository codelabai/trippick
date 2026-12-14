"""TRIPPICK 브랜드 자산 생성기 — 로고 마크(SVG)와 파비콘·터치 아이콘(PNG).

심볼: 바다→밤하늘 그라데이션 둥근 사각형 + 이륙하는 흰 비행기(Font Awesome Free 'plane', CC BY 4.0) + 코랄 검증 체크 배지
     = "떠나기 전에, 검증부터". PNG 는 같은 SVG 를 Chromium(Playwright)으로 렌더링해 모양이 어긋나지 않게 한다.
실행: python ui/assets/make_brand.py   (pip install playwright && playwright install chromium 필요)
"""
from __future__ import annotations

from pathlib import Path

OUT = Path(__file__).parent
TEAL, NAVY, CORAL = "#0e7490", "#0b2545", "#f97316"
# Font Awesome Free 6.5.2 solid/plane (viewBox 576x512) — https://fontawesome.com/license/free
PLANE = ("M482.3 192c34.2 0 93.7 29 93.7 64c0 36-59.5 64-93.7 64l-116.6 0L265.2 495.9c-5.7 10-16.3 16.1-27.8 16.1l-56.2 0c-10.6 0-18.3-10.2-15.4-20.4"
         "l49-171.6L112 320 68.8 377.6c-3 4-7.8 6.4-12.8 6.4l-42 0c-7.8 0-14-6.3-14-14c0-1.3 .2-2.6 .5-3.9L32 256 .5 145.9c-.4-1.3-.5-2.6-.5-3.9"
         "c0-7.8 6.3-14 14-14l42 0c5 0 9.8 2.4 12.8 6.4L112 192l102.9 0-49-171.6C162.9 10.2 170.6 0 181.2 0l56.2 0c11.5 0 22.1 6.2 27.8 16.1"
         "L365.7 192l116.6 0z")


def mark_svg(size: int = 64) -> str:
    # 비행기: 576x512 → 폭 40 으로 줄이고 -32° 기울여 이륙하는 각도로, 사각형 중앙에서 살짝 왼쪽 위
    plane = f'<g transform="translate(30 30) rotate(-32) translate(-20 -17.8) scale(0.0694)"><path d="{PLANE}" fill="#fff"/></g>'
    badge = (f'<circle cx="49" cy="49" r="11" fill="{CORAL}" stroke="#fff" stroke-width="2.6"/>'
             '<path d="M44.2 49.2l3.4 3.4 6.4-6.8" fill="none" stroke="#fff" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="{size}" height="{size}">'
            f'<defs><linearGradient id="tp-g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{TEAL}"/>'
            f'<stop offset="1" stop-color="{NAVY}"/></linearGradient></defs>'
            f'<rect x="1" y="1" width="62" height="62" rx="15" fill="url(#tp-g)"/>{plane}{badge}</svg>')


def render_png(svg: str, px: int, path: Path, pad: int = 0) -> None:
    from playwright.sync_api import sync_playwright
    inner = svg.replace('width="64" height="64"', f'width="{px - 2 * pad}" height="{px - 2 * pad}"')
    page_html = f'<html><body style="margin:0;background:transparent"><div style="padding:{pad}px;width:{px - 2 * pad}px">{inner}</div></body></html>'
    with sync_playwright() as p:
        br = p.chromium.launch()
        pg = br.new_page(viewport={"width": px, "height": px}, device_scale_factor=1)
        pg.set_content(page_html)
        pg.screenshot(path=str(path), omit_background=True, clip={"x": 0, "y": 0, "width": px, "height": px})
        br.close()


if __name__ == "__main__":
    svg = mark_svg()
    (OUT / "mark.svg").write_text(svg, encoding="utf-8")
    render_png(svg, 256, OUT / "favicon.png")
    render_png(svg, 32, OUT / "favicon-32.png")
    render_png(svg, 180, OUT / "apple-touch-icon.png", pad=10)
    print("ok:", sorted(p.name for p in OUT.iterdir() if p.suffix in (".svg", ".png")))
