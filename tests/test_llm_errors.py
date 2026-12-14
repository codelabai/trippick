"""외부 LLM 요청이 API 키를 URL 에 싣지 않고, 만료된 모델을 쓰지 않는지 (2026-12-15 키 노출·모델 만료 사건의 재발 방지)."""
import json

import httpx

from app.agents import llm
from app.agents.llm import RemoteLLM, redact, safe_error
from app.ops.ledger import MODEL_NAMES

FAKE_KEY = "AQ.Ab8FakeKeyForTests_1234567890abcdefXYZ"


def test_redact_and_safe_error():
    url = f"https://generativelanguage.googleapis.com/v1beta/models/x:generateContent?key={FAKE_KEY}"
    assert FAKE_KEY not in redact(url)
    req = httpx.Request("POST", url)
    e = httpx.HTTPStatusError(f"Client error '404' for url '{url}'", request=req,
                              response=httpx.Response(404, request=req, json={"error": {"message": "no longer available"}}))
    assert FAKE_KEY not in safe_error(e) and safe_error(e).startswith("HTTP 404")


def test_gemini_key_in_header_and_current_models(monkeypatch):
    assert not any("gemini-2.5" in MODEL_NAMES[t] for t in ("small", "medium", "large"))
    seen = {}

    def fake_post(url, **kw):
        seen.update(url=url, params=kw.get("params"), headers=kw.get("headers") or {})
        return httpx.Response(200, request=httpx.Request("POST", url),
                              json={"candidates": [{"content": {"parts": [{"text": json.dumps({"lines": ["a"]})}]}}]})

    monkeypatch.setattr(llm.httpx, "post", fake_post)
    RemoteLLM("gemini", FAKE_KEY).complete("p", "small")
    assert FAKE_KEY not in seen["url"] and not seen["params"] and seen["headers"].get("x-goog-api-key") == FAKE_KEY
    assert MODEL_NAMES["small"] in seen["url"]


def test_rewrite_failure_falls_back_without_key_in_log(monkeypatch, caplog):
    def boom(url, **kw):
        req = httpx.Request("POST", url + "?key=" + FAKE_KEY)
        raise httpx.HTTPStatusError("404 for url " + str(req.url), request=req, response=httpx.Response(404, request=req, json={}))

    monkeypatch.setattr(llm.httpx, "post", boom)
    lines = ["문장 [R1] 3%"]
    assert RemoteLLM("gemini", FAKE_KEY).rewrite(lines, "small") == lines
    assert FAKE_KEY not in caplog.text
