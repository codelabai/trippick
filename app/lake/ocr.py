"""스캔 문서 OCR 신뢰도 폴백과 노후 문서 정규화. (Day027 스캔 PDF + OCR confidence fallback)

페이지 처리 순서:
 1) 텍스트 레이어가 있으면 그대로 사용(가장 정확, 무료)
 2) 없으면 1차 OCR(빠르고 저렴한 엔진 — 실무: Tesseract·PaddleOCR)
 3) 신뢰도 < 기준이면 2차 OCR(정확하지만 비싼 엔진 — 실무: 클라우드 OCR·Upstage)
 4) 그래도 낮으면 '사람 검토' 큐로 보내고 검색 인덱스에서 제외한다

모의 모드에서는 같은 인터페이스(이미지 → 텍스트, 신뢰도)를 가진 가짜 엔진을 쓴다.
가짜 엔진의 '이미지'는 원문 바이트를 두 벌 싣고 일부를 훼손한 것이다.
1차 엔진은 한 벌만 읽고, 2차 엔진은 두 벌을 대조해 복원한다(그래서 더 정확하다).
문서 자체가 물리적으로 훼손된(얼룩) 부분은 두 벌 모두에서 사라져 2차로도 복원되지 않는다.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Callable

OcrEngine = Callable[[bytes], tuple[str, float]]  # 이미지 → (텍스트, 0~1 신뢰도)

OCR_THRESHOLD = 0.85
FAST_COST = 0.001      # 페이지당 비용(만 원) — 실무의 엔진별 비용 차이를 흉내 낸다
ACCURATE_COST = 0.01


@dataclass
class Page:
    number: int
    text_layer: str = ""  # 디지털 PDF 에 이미 있는 텍스트
    image: bytes = b""    # 스캔 이미지


@dataclass
class PageResult:
    number: int
    text: str
    method: str           # text_layer / ocr_fast / ocr_accurate / needs_review
    confidence: float
    cost: float = 0.0
    notes: list[str] = field(default_factory=list)


# ---------------------------------------------------------------- 모의 OCR 엔진
# 이미지 형식: [원문 길이 4바이트][1벌][2벌]. 훼손된 바이트는 0x00 으로 지워져 있다.

def _decode_copy(raw: bytes) -> str:
    # 지워진 글자(한글 1자 = 0x00 3바이트)를 "□" 한 글자로 표시한다
    return re.sub(r"\x00+", lambda m: "□" * max(1, len(m.group()) // 3), raw.decode("utf-8", errors="replace"))


def fast_engine(image: bytes) -> tuple[str, float]:
    """1차 엔진: 한 벌만 읽는다. 빠르고 싸지만 훼손에 약하다."""
    n = int.from_bytes(image[:4], "little")
    copy1 = image[4:4 + n]
    conf = round(sum(b != 0 for b in copy1) / max(len(copy1), 1), 2)
    return _decode_copy(copy1), conf


def accurate_engine(image: bytes) -> tuple[str, float]:
    """2차 엔진: 두 벌을 대조해 한쪽이라도 살아 있는 바이트를 복원한다."""
    n = int.from_bytes(image[:4], "little")
    copy1, copy2 = image[4:4 + n], image[4 + n:4 + 2 * n]
    merged = bytes(b1 or b2 for b1, b2 in zip(copy1, copy2))
    conf = round(sum(b != 0 for b in merged) / max(len(merged), 1), 2)
    return _decode_copy(merged), conf


def process_page(page: Page, fast: OcrEngine = fast_engine, accurate: OcrEngine = accurate_engine,
                 threshold: float = OCR_THRESHOLD) -> PageResult:
    if len(page.text_layer.strip()) >= 20:
        return PageResult(page.number, page.text_layer, "text_layer", 1.0)
    text, conf = fast(page.image)
    cost = FAST_COST
    if conf >= threshold:
        return PageResult(page.number, text, "ocr_fast", conf, cost)
    text2, conf2 = accurate(page.image)
    cost += ACCURATE_COST
    if conf2 >= threshold:
        return PageResult(page.number, text2, "ocr_accurate", conf2, cost)
    best_text, best_conf = (text2, conf2) if conf2 >= conf else (text, conf)
    return PageResult(page.number, best_text, "needs_review", best_conf, cost, ["사람 검토 필요 — 인덱스에서 제외"])


# ---------------------------------------------------------------- 노후 문서 정규화
# 오래된 문서는 전각 문자·한자 용어가 섞여 있어 그대로는 검색이 잘 안 된다.
OLD_FORMS = {"ㆍ": "·", "∼": "~", "（": "(", "）": ")", "　": " "}
HANJA_TERMS = {"走行": "이동", "交換": "교환", "事故": "사고"}


def normalize_old_text(text: str) -> tuple[str, list[str]]:
    """전각 문자, 한자 용어, 줄바꿈 끊김을 정리하고 무엇을 바꿨는지 기록한다."""
    notes = []
    t = text
    for a, b in OLD_FORMS.items():  # NFKC 보다 먼저: NFKC 가 'ㆍ' 를 다른 문자로 바꾸기 때문
        t = t.replace(a, b)
    t = unicodedata.normalize("NFKC", t)
    for h, k in HANJA_TERMS.items():
        if h in t:
            t = t.replace(h, f"{k}({h})")
            notes.append(f"한자 용어 변환: {h}→{k}")
    t = re.sub(r"(\w)-\n(\w)", r"\1\2", t)
    t = re.sub(r"[ \t]+", " ", t)
    return t.strip(), notes


def document_report(results: list[PageResult]) -> dict:
    methods = ("text_layer", "ocr_fast", "ocr_accurate", "needs_review")
    return {"pages": len(results),
            "by_method": {m: sum(r.method == m for r in results) for m in methods},
            "avg_confidence": round(sum(r.confidence for r in results) / len(results), 3) if results else 0.0,
            "cost": round(sum(r.cost for r in results), 4),
            "review_pages": [r.number for r in results if r.method == "needs_review"]}
