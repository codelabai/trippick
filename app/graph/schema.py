"""그래프 스키마: 허용 라벨·관계·방향을 코드로 못 박는다. (Day036 제약 스키마 기반 추출)

  (Package)-[:IS_PRODUCT]->(Product)-[:SUPPLIED_BY]->(Supplier)
  (Product)-[:HAS_COMPONENT]->(Component)
  (Alert)-[:AFFECTS]->(Product)        경보 대상 상품 (시즌 범위는 Alert 속성)
  (Alert)-[:TARGETS]->(Component)      경보 대상 구성요소
  (Package)-[:ALERT_DONE]->(Alert)     운영 조치 이력에 남은 경보 조치 완료 기록

고객·지점 같은 엔티티는 일부러 스키마에 넣지 않는다. 고객은 개인정보라 그래프에 남기지 않고,
지점은 질문 유형에 필요하지 않다. 추출기가 이런 항목을 만들면 검증 층이 버리고 이유를 남긴다.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, field_validator

Label = Literal["Package", "Product", "Supplier", "Component", "Alert"]
RelType = Literal["IS_PRODUCT", "SUPPLIED_BY", "HAS_COMPONENT", "AFFECTS", "TARGETS", "ALERT_DONE"]

ALLOWED = {
    ("IS_PRODUCT", "Package", "Product"),
    ("SUPPLIED_BY", "Product", "Supplier"),
    ("HAS_COMPONENT", "Product", "Component"),
    ("AFFECTS", "Alert", "Product"),
    ("TARGETS", "Alert", "Component"),
    ("ALERT_DONE", "Package", "Alert"),
}
KEY_PROP = {"Package": "id", "Alert": "id", "Product": "name", "Supplier": "name", "Component": "name"}
LABELS = {"Package", "Product", "Supplier", "Component", "Alert"}
REL_TYPES = {r for r, _, _ in ALLOWED}


class Node(BaseModel):
    label: Label
    key: str
    props: dict = {}

    @field_validator("key")
    @classmethod
    def not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("빈 엔티티 이름")
        return v.strip()


class Edge(BaseModel):
    type: RelType
    src: str          # "Label:key"
    dst: str
    evidence: str     # 근거 청크 id — 벡터 인덱스와 같은 id (공유 ID, Day037)

    def check_direction(self) -> None:
        s, d = self.src.split(":", 1)[0], self.dst.split(":", 1)[0]
        if (self.type, s, d) not in ALLOWED:
            raise ValueError(f"허용되지 않은 관계 방향: ({s})-[:{self.type}]->({d})")
