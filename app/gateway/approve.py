"""보안 검토 승인: 지금의 MCP 서버 지문을 기준값(approved_servers.json)으로 저장한다.

Tool 정의(이름·설명·인자·파괴성)를 바꾸면 Gateway 가 그 서버를 끈다. 검토를 마친 뒤에만 이 명령으로 기준값을 갱신한다.
실행: python -m app.gateway.approve
"""
import json
from pathlib import Path

from .gateway import Gateway

if __name__ == "__main__":
    g = Gateway()
    Path(__file__).with_name("approved_servers.json").write_text(json.dumps(g.current_fp, indent=2), encoding="utf-8")
    print({k: v[:12] for k, v in g.current_fp.items()})
