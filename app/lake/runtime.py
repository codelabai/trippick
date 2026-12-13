"""Knowledge Lake 싱글턴 — API·MCP 서버·평가가 같은 색인을 쓴다(기준일 데이터 폴더마다 하나)."""
from __future__ import annotations

import threading

from ..config import settings
from .lake import KnowledgeLake

_lock = threading.Lock()
_lakes: dict[str, KnowledgeLake] = {}


def lake() -> KnowledgeLake:
    key = str(settings.data_dir)
    with _lock:
        if key not in _lakes:
            _lakes[key] = KnowledgeLake().build()
        return _lakes[key]
