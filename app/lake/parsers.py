"""문서 파서 6종: Markdown · HTML · XLSX · PPTX · HWPX · 스캔 → 섹션 목록. (Day024~027)

섹션 = (제목, 본문, 문단 분류). Markdown 의 `<!-- class: internal -->` 주석은 다음 섹션부터
다른 분류 주석이 나올 때까지 적용되는 문단 단위 분류다. (Day034 청크 단위 권한 → Knowledge Lake 분류 등급)
"""
from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree as ET

from openpyxl import load_workbook


@dataclass
class Section:
    heading: str
    text: str
    cls: str | None = None  # None 이면 문서 분류를 그대로 따른다(public / internal / restricted)
    meta: dict = field(default_factory=dict)   # 스캔 페이지의 OCR 방법·신뢰도·사람 검토 여부 등


CLASS_RE = re.compile(r"<!--\s*class:\s*(public|internal|restricted)\s*-->")


def parse_markdown(path: Path) -> list[Section]:
    sections: list[Section] = []
    heading, buf, cls = "개요", [], None

    def flush():
        body = "\n".join(l for l in buf if l.strip()).strip()
        if body:
            sections.append(Section(heading, body, cls_at_heading))

    cls_at_heading = None
    for line in path.read_text(encoding="utf-8").splitlines():
        m = CLASS_RE.search(line)
        if m:
            cls = m.group(1)
            continue
        if line.startswith("#"):
            flush()
            heading, buf, cls_at_heading = line.lstrip("#").strip(), [], cls
            continue
        buf.append(line)
    flush()
    return sections


class _HtmlCollector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.sections: list[Section] = []
        self._tag = None
        self._heading = "개요"
        self._buf: list[str] = []

    def handle_starttag(self, tag, attrs):
        self._tag = tag

    def handle_endtag(self, tag):
        self._tag = None

    def handle_data(self, data):
        data = data.strip()
        if not data or self._tag in (None, "title", "style", "script"):
            return
        if self._tag in ("h1", "h2", "h3"):
            self._flush()
            self._heading = data
        elif self._tag in ("p", "li", "td"):
            self._buf.append(data)

    def _flush(self):
        if self._buf:
            self.sections.append(Section(self._heading, "\n".join(self._buf)))
            self._buf = []

    def close(self):
        super().close()
        self._flush()


def parse_html(path: Path) -> list[Section]:
    p = _HtmlCollector()
    p.feed(path.read_text(encoding="utf-8"))
    p.close()
    return p.sections


def parse_xlsx(path: Path) -> list[Section]:
    """표의 한 행을 '열이름: 값' 문장 하나로 바꾼다. 표 구조가 검색 문장 안에 남도록 한다."""
    wb = load_workbook(path, read_only=True)
    sections = []
    for ws in wb.worksheets:
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            continue
        header = [str(h) for h in rows[0]]
        for row in rows[1:]:
            cells = dict(zip(header, ["" if v is None else str(v) for v in row]))
            heading = f"{ws.title} " + " ".join(cells.get(h, "") for h in header[:2])
            text = " / ".join(f"{k}: {v}" for k, v in cells.items())
            sections.append(Section(heading.strip(), text))
    return sections


# ---------------------------------------------------------------- PPTX (trippick-rag, ZIP + DrawingML)
A_NS = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def parse_pptx(path: Path) -> list[Section]:
    """python-pptx 없이 ppt/slides/slideN.xml 의 a:t 를 읽는다. 첫 줄이 제목, 나머지가 본문이다.
    이미지는 글자를 읽을 수 없으므로 '[이미지 n개: 설명 필요]' 표시를 남겨 사람이 보완하게 한다."""
    out = []
    with zipfile.ZipFile(path) as z:
        names = sorted((n for n in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)), key=lambda n: int(re.findall(r"\d+", n)[0]))
        for n in names:
            num = int(re.findall(r"\d+", n)[0])
            root = ET.fromstring(z.read(n))
            lines = [t for p in root.iter(f"{A_NS}p") if (t := "".join(x.text or "" for x in p.iter(f"{A_NS}t")).strip())]
            rels = f"ppt/slides/_rels/slide{num}.xml.rels"
            images = z.read(rels).decode().count("/image") if rels in z.namelist() else 0
            body = ". ".join(lines[1:]) + ("." if lines[1:] else "")
            if images:
                body += f" [이미지 {images}개: 설명 필요]"
            out.append(Section(f"슬라이드 {num} {lines[0] if lines else ''}".strip(), body.strip(), meta={"slide": num, "images": images}))
    return out


# ---------------------------------------------------------------- HWPX (Day025)
# 한국 금융권·공공기관의 규정 문서는 현실적으로 한글(HWPX) 형식인 경우가 많다.
# HWPX 는 ZIP 안에 XML(OWPML)이 들어 있어 표준 라이브러리만으로 파싱할 수 있다.
HP_NS = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"


def _hwpx_paragraph_text(p: ET.Element) -> str:
    """문단 바로 아래 run 의 글자만 읽는다(문단 안 표의 글자는 제외)."""
    return "".join(t.text or "" for run in p.findall(f"{HP_NS}run") for t in run.findall(f"{HP_NS}t")).strip()


def _hwpx_table_rows(tbl: ET.Element) -> list[list[str]]:
    rows = []
    for tr in tbl.iter(f"{HP_NS}tr"):
        rows.append([" ".join(filter(None, (_hwpx_paragraph_text(p) for p in tc.iter(f"{HP_NS}p")))) for tc in tr.iter(f"{HP_NS}tc")])
    return rows


ARTICLE_RE = re.compile(r"^(제\s*\d+\s*조(?:의\s*\d+)?)\s*(\(.*?\))?")


def parse_hwpx(path: Path) -> list[Section]:
    """HWPX 를 섹션 목록으로 바꾼다. 규정 문서의 '제n조' 가 자연스러운 인용 단위가 된다.

    - 본문 문단은 '제n조' 단위로 묶는다(Day025 split_articles 와 같은 기준)
    - 표는 '열이름: 값' 문장으로 풀어 XLSX 와 같은 방식으로 검색되게 한다
    """
    paragraphs, tables = [], []
    with zipfile.ZipFile(path) as z:
        names = sorted((n for n in z.namelist() if re.fullmatch(r"Contents/section\d+\.xml", n)),
                       key=lambda n: int(re.findall(r"\d+", n)[0]))
        for name in names:
            root = ET.fromstring(z.read(name))
            in_table = {id(pp) for tbl in root.iter(f"{HP_NS}tbl") for pp in tbl.iter(f"{HP_NS}p")}
            tables += [_hwpx_table_rows(tbl) for tbl in root.iter(f"{HP_NS}tbl")]
            paragraphs += [t for pp in root.iter(f"{HP_NS}p") if id(pp) not in in_table and (t := _hwpx_paragraph_text(pp))]

    sections: list[Section] = []
    cur_heading, buf = "전문", []

    def flush():
        body = chr(10).join(buf).strip()
        if body:
            sections.append(Section(cur_heading, body))

    for para in paragraphs:
        if m := ARTICLE_RE.match(para):
            flush()
            cur_heading, buf = re.sub(r"\s+", "", m.group(1)) + (f"({m.group(2).strip('()')})" if m.group(2) else ""), []
        buf.append(para)
    flush()

    for rows in tables:
        if not rows:
            continue
        header, *body = rows
        for row in body:
            cells = dict(zip(header, row))
            text = " / ".join(f"{k}: {v}" for k, v in cells.items() if v)
            if text.strip():
                sections.append(Section(f"표 — {header[0]}: {row[0]}", text))
    return sections


# ---------------------------------------------------------------- 스캔 문서 OCR (Day027)
def parse_scan(path: Path) -> list[Section]:
    """스캔 문서를 OCR 폴백 체인으로 처리해 섹션 목록으로 바꾼다.

    - 신뢰도가 기준에 못 미치는 페이지(needs_review)는 인덱스에서 제외한다
    - 노후 문서 정규화(전각·한자)를 적용하고, 섹션 제목에 OCR 방법과 신뢰도를 남겨
      인용 카드에서 출처의 품질을 알 수 있게 한다
    """
    import base64
    import json

    from .ocr import Page, document_report, normalize_old_text, process_page

    payload = json.loads(path.read_text(encoding="utf-8"))
    results = []
    for pg in payload["pages"]:
        page = Page(pg["number"], image=base64.b64decode(pg["image_b64"]))
        r = process_page(page)
        r.heading = pg["heading"]  # 사람이 읽는 제목은 스캔과 별도로 보존
        results.append(r)
    rep = document_report(results)

    sections: list[Section] = []
    for r in results:
        meta = {"page": r.number, "method": r.method, "confidence": r.confidence, "title": r.heading, "cost": r.cost,
                "inspected_at": payload.get("inspected_at", ""), "summary": rep}
        if r.method == "needs_review":
            # 사람 검토 전까지 검색되지 않아야 한다 — 본문 없이 '검토 대기' 기록만 남긴다(판정 에이전트가 이 사실을 알린다)
            sections.append(Section(f"{r.heading} (스캔 p{r.number}·사람 검토 대기 신뢰도 {r.confidence})", "", meta=meta | {"needs_review": True}))
            continue
        text, _notes = normalize_old_text(r.text)
        if text:
            sections.append(Section(f"{r.heading} (스캔 p{r.number}·{r.method} 신뢰도 {r.confidence})", text, meta=meta))
    return sections


PARSERS = {".md": parse_markdown, ".html": parse_html, ".xlsx": parse_xlsx, ".pptx": parse_pptx, ".hwpx": parse_hwpx, ".scan": parse_scan}


def parse_file(path: Path) -> list[Section]:
    try:
        return PARSERS[path.suffix.lower()](path)
    except KeyError:
        raise ValueError(f"지원하지 않는 형식: {path.suffix}") from None
