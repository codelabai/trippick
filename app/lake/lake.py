"""Knowledge Lake — 원천(raw) → 정제(clean) → 색인(index) + 관계 그래프. (Day095 설계, Day097 파이프라인, Day098 인덱싱, Day036~038)

인입 부품(파서 6종·OCR 폴백·개인정보 마스킹·문장 단위 청킹·GraphRAG)을 층으로 묶었다.

- raw   : 매니페스트에 등록된 원본 파일. 파일 해시·크기·형식만 기록한다(원본은 바꾸지 않는다)
- clean : 파싱 → 개인정보 마스킹 → 섹션 분류(문서 분류 + 문단 분류 주석). 실패 파일·OCR 검토 대기 페이지는 숨기지 않고 남긴다
- index : 문장 단위 청크 + 메타데이터(패키지·분류·날짜·출처) → BM25 + 해시 임베딩
- graph : 같은 청크에서 패키지→상품←여행 경보→구성요소 관계를 뽑아 제약 스키마로 검증(근거 청크 id 공유)

검색은 '분류 필터 → 패키지 필터 → BM25·벡터 → RRF → 리랭킹' 순서다. 분류 필터를 가장 먼저 적용해야
점수·개수로 공급 원가 같은 제한 자료의 존재가 새지 않는다(Day033 권한 사전 필터, Day087 LLM08).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from ..config import settings
from ..domain import CLASS_RANK, find_vehicles
from .bm25 import BM25
from .embedding import HashEmbedder, cosine
from .masking import mask_pii
from .parsers import parse_file
from .textutil import words

SENT_RE = re.compile(r"(?<=[.!?])\s+|\n+")
RRF_K = 60


def split_sentences(text: str) -> list[str]:
    return [s.strip() for s in SENT_RE.split(text) if s and s.strip()]


def chunk_section(text: str, max_chars: int = 220) -> list[str]:
    if " / " in text and ": " in text:          # 표의 한 행은 자르지 않는다(셀 구조 보존)
        return [text]
    chunks, cur = [], ""
    for s in split_sentences(text):
        if cur and len(cur) + len(s) + 1 > max_chars:
            chunks.append(cur)
            cur = s
        else:
            cur = f"{cur} {s}".strip()
    if cur:
        chunks.append(cur)
    return chunks


@dataclass
class Chunk:
    chunk_id: str
    doc_id: str
    title: str
    heading: str
    text: str
    cls: str
    vehicles: list[str]
    date: str
    category: str
    source: str
    meta: dict = field(default_factory=dict)

    @property
    def search_text(self) -> str:
        return f"{self.title} {self.heading} {self.text}"

    def age_days(self, today: dt.date) -> int:
        return (today - dt.date.fromisoformat(self.date)).days

    def to_dict(self, today: dt.date | None = None) -> dict:
        d = {"chunk_id": self.chunk_id, "doc_id": self.doc_id, "title": self.title, "heading": self.heading, "text": self.text,
             "class": self.cls, "vehicles": self.vehicles, "date": self.date, "category": self.category, "source": self.source}
        if today:
            d["age_days"] = self.age_days(today)
        return d | {k: v for k, v in self.meta.items() if k in ("page", "method", "confidence")}


@dataclass
class LayerReport:
    raw: list[dict] = field(default_factory=list)
    clean: list[dict] = field(default_factory=list)
    failed: list[dict] = field(default_factory=list)
    review: list[dict] = field(default_factory=list)     # OCR 사람 검토 대기 페이지
    masked: dict = field(default_factory=dict)
    ms: dict = field(default_factory=dict)

    def summary(self) -> dict:
        return {"raw_files": len(self.raw), "clean_docs": len(self.clean), "failed": self.failed, "review": self.review,
                "masked": self.masked, "ms": self.ms, "by_class": _count(self.clean, "class"), "by_format": _count(self.raw, "format")}


def _count(rows: list[dict], key: str) -> dict:
    out: dict = {}
    for r in rows:
        out[r[key]] = out.get(r[key], 0) + 1
    return out


class KnowledgeLake:
    def __init__(self, data_dir: Path | None = None, embedder: HashEmbedder | None = None):
        self.data_dir = data_dir or settings.data_dir
        self.embedder = embedder or HashEmbedder("synonym")
        self.chunks: list[Chunk] = []
        self.docs: dict[str, dict] = {}
        self.scans: dict[str, dict] = {}      # 패키지ID → 공급사 감사 보고서 페이지별 OCR 결과
        self.report = LayerReport()
        self.today = settings.today
        self.graph = None

    # ------------------------------------------------------------------ 인입 파이프라인
    def build(self) -> "KnowledgeLake":
        manifest = json.loads((self.data_dir / "manifest.json").read_text(encoding="utf-8"))
        rep = self.report
        t0 = time.perf_counter()
        for d in manifest["documents"]:
            path = self.data_dir / d["path"]
            raw = path.read_bytes()
            rep.raw.append({"doc_id": d["doc_id"], "path": d["path"], "format": path.suffix.lstrip("."), "bytes": len(raw),
                            "sha256": hashlib.sha256(raw).hexdigest()[:16]})
        t1 = time.perf_counter()
        for d in manifest["documents"]:
            self.docs[d["doc_id"]] = d
            try:
                sections = parse_file(self.data_dir / d["path"])
            except Exception as e:  # 실패는 숨기지 않는다 — 사유와 함께 남기고 다음 문서로 (Day097)
                rep.failed.append({"doc_id": d["doc_id"], "reason": f"{type(e).__name__}: {e}"})
                continue
            n = 0
            for sec in sections:
                if "page" in sec.meta:
                    vid = d["vehicles"][0]
                    scan = self.scans.setdefault(vid, {"doc_id": d["doc_id"], "inspected_at": sec.meta.get("inspected_at", ""), "pages": [],
                                                       "summary": sec.meta.get("summary", {})})
                    scan["pages"].append({k: sec.meta[k] for k in ("page", "title", "method", "confidence")} | {"chunk_ids": []})
                if sec.meta.get("needs_review"):
                    rep.review.append({"doc_id": d["doc_id"], "page": sec.meta["page"], "title": sec.meta["title"],
                                       "confidence": sec.meta["confidence"]})
                    continue
                cls = sec.cls or d["class"]
                if CLASS_RANK[cls] < CLASS_RANK[d["class"]]:
                    cls = d["class"]          # 문단 분류는 문서 분류보다 넓어질 수 없다
                text, counts = mask_pii(sec.text)
                for k, v in counts.items():
                    rep.masked[k] = rep.masked.get(k, 0) + v
                found = find_vehicles(sec.heading + " " + text)
                # 여러 패키지를 담은 문서(패키지대장·운영 이력)는 그 행·섹션의 패키지만, 한 패키지 문서는 문서 패키지
                vehicles = (found or d["vehicles"]) if len(d["vehicles"]) > 1 else sorted(set(d["vehicles"]) | set(found))
                for piece in chunk_section(text):
                    c = Chunk(f"{d['doc_id']}#c{n}", d["doc_id"], d["title"], sec.heading, piece, cls, vehicles, d["date"],
                              d["category"], d.get("source", ""), {k: sec.meta[k] for k in ("page", "method", "confidence") if k in sec.meta})
                    self.chunks.append(c)
                    if "page" in sec.meta:
                        self.scans[d["vehicles"][0]]["pages"][-1]["chunk_ids"].append(c.chunk_id)
                    n += 1
            rep.clean.append({"doc_id": d["doc_id"], "class": d["class"], "sections": len(sections), "chunks": n})
        t2 = time.perf_counter()
        self._bm25 = BM25([c.search_text for c in self.chunks])
        self._vecs = [self.embedder.embed(c.search_text) for c in self.chunks]
        t3 = time.perf_counter()
        from ..graph.store import build_graph
        self.graph = build_graph(self.chunks)
        rep.ms = {"raw": round((t1 - t0) * 1000, 1), "clean": round((t2 - t1) * 1000, 1), "index": round((t3 - t2) * 1000, 1),
                  "graph": round((time.perf_counter() - t3) * 1000, 1)}
        return self

    # ------------------------------------------------------------------ 검색
    def search(self, query: str, max_class: str = "public", vehicles: list[str] | None = None, k: int = 4,
               categories: tuple[str, ...] | None = None) -> list[dict]:
        allowed = [i for i, c in enumerate(self.chunks) if CLASS_RANK[c.cls] <= CLASS_RANK[max_class] and "□" not in c.text]
        if categories:
            allowed = [i for i in allowed if self.chunks[i].category.startswith(categories)]
        if vehicles:
            scoped = [i for i in allowed if set(vehicles) & set(self.chunks[i].vehicles)]
            allowed = scoped or allowed
        if not allowed:
            return []
        qv = self.embedder.embed(query)
        bm = sorted(allowed, key=lambda i: -self._bm25.score(query, i))
        vs = {i: cosine(qv, self._vecs[i]) for i in allowed}
        vr = sorted(allowed, key=lambda i: -vs[i])
        rrf: dict[int, float] = {}
        for rank_list in (bm[:20], vr[:20]):
            for r, i in enumerate(rank_list):
                rrf[i] = rrf.get(i, 0.0) + 1 / (RRF_K + r + 1)
        qw = set(words(query))
        scored = []
        for i in sorted(rrf, key=lambda i: (-rrf[i], i))[:12]:
            c = self.chunks[i]
            cover = len(qw & set(words(c.search_text))) / max(len(qw), 1)
            veh = 0.15 if vehicles and set(vehicles) & set(c.vehicles) else 0.0
            scored.append((round(0.55 * cover + 0.35 * vs[i] + veh, 4), i))
        scored.sort(key=lambda t: (-t[0], t[1]))
        return [self.chunks[i].to_dict(self.today) | {"score": s} for s, i in scored[:k]]

    def get(self, chunk_id: str) -> Chunk | None:
        return next((c for c in self.chunks if c.chunk_id == chunk_id), None)

    def find(self, doc_id: str, pred, max_class: str = "internal") -> Chunk | None:
        return next((c for c in self.chunks if c.doc_id == doc_id and CLASS_RANK[c.cls] <= CLASS_RANK[max_class] and pred(c)), None)

    def documents(self, max_class: str) -> list[dict]:
        out = []
        for d in self.docs.values():
            if CLASS_RANK[d["class"]] <= CLASS_RANK[max_class]:
                n = sum(1 for c in self.chunks if c.doc_id == d["doc_id"] and CLASS_RANK[c.cls] <= CLASS_RANK[max_class])
                out.append({k: d[k] for k in ("doc_id", "title", "category", "class", "date", "vehicles", "source")} | {"chunks": n})
        return sorted(out, key=lambda x: (x["category"], x["doc_id"]))
