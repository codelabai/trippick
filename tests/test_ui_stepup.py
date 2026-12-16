"""권한 상승 화면의 빈 비밀번호는 인가 서버로 보내지 않는다 — 빈 폼 필드는 FastAPI 가 missing 으로 보고 422 를 돌려준다."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ui"))

import tp_client  # noqa: E402


def test_step_up_empty_password_stays_in_client(monkeypatch):
    calls, errors = [], []
    monkeypatch.setattr(tp_client, "oauth_login", lambda *a, **kw: calls.append((a, kw)))
    monkeypatch.setattr(tp_client.st, "error", errors.append)
    assert tp_client.step_up("") is False
    assert not calls
    assert errors and "비밀번호를 입력해 주세요" in errors[0]
