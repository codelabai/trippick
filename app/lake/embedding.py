"""임베딩. (Day030 임베딩 모델 비교)

기본값은 API 키 없이 동작하는 '해시 임베딩'이다. 토큰을 해시로 768차원에 흩뿌려 정규화한다.
의미를 이해하지는 못하지만 결과가 항상 같아 실습·테스트·평가가 흔들리지 않는다.
실제 서비스에서는 embed() 를 가진 클래스만 바꿔 끼우면 된다(인터페이스 동일).

비교용 변형(eval/compare.py):
- word   : 어절만
- bigram : 어절 + 한글 2-gram — 조사 문제를 보완한다
- synonym: bigram + 여행 동의어 — '여권'과 '비자', '호텔'과 '숙소'를 가깝게 만든다(운영 기본값)
"""
from __future__ import annotations

import hashlib
import math

from .textutil import tokens, words

SYNONYMS = {
    "항공": "flight", "비행기": "flight", "항공편": "flight", "결항": "flight",
    "숙소": "stay", "호텔": "stay", "리조트": "stay", "객실": "stay",
    "비자": "visa", "여권": "visa", "입국": "visa", "출입국": "visa",
    "경보": "alert", "여행경보": "alert", "납치": "alert", "주의보": "alert",
    "휴양": "beach", "해변": "beach", "바다": "beach",
    "미식": "food", "맛집": "food", "식도락": "food",
    "가족": "family", "아이": "family", "동행": "family",
    "자연": "nature", "기차": "nature", "설경": "nature",
    "환율": "fx", "엔화": "fx", "유로": "fx",
    "위험": "risk", "리스크": "risk", "안전": "risk", "테러": "risk",
    "감사": "audit", "점검": "audit", "조치": "audit",
    "원가": "cost", "공급가": "cost", "수수료": "cost",
    "자연재해": "disaster", "태풍": "disaster", "지진": "disaster",
}


class HashEmbedder:
    def __init__(self, mode: str = "synonym", dim: int = 768):
        self.mode, self.dim = mode, dim
        self.name = f"hash-{mode}-{dim} (mock)"

    def _idx(self, tok: str) -> tuple[int, float]:
        h = hashlib.md5(tok.encode("utf-8")).digest()
        return int.from_bytes(h[:4], "little") % self.dim, (1.0 if h[4] % 2 else -1.0)

    def embed(self, text: str) -> list[float]:
        toks = words(text) if self.mode == "word" else tokens(text)
        if self.mode == "synonym":
            low = text.lower()
            toks += [f"@{v}" for k, v in SYNONYMS.items() if k in low]
        vec = [0.0] * self.dim
        for t in toks:
            i, sign = self._idx(t)
            vec[i] += sign * (0.5 if t.startswith("#") else 1.0)
        norm = math.sqrt(sum(x * x for x in vec)) or 1.0
        return [x / norm for x in vec]


def cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))
