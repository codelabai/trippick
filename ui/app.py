"""TRIPPICK 화면. (Day020 Streamlit, Day107 클라이언트, Day008 SSE 수신, Day009·010 OAuth/OIDC 클라이언트)

실행: streamlit run ui/app.py
인가 서버(:8051)·API(:8050)·제휴사 A2A 에이전트 2곳(:8052·:8053)이 없으면 boot_api() 가 자식 프로세스로 띄운다(Streamlit Cloud 대응).

화면 구조 — 상용 여행 플랫폼처럼:
- 비로그인: 랜딩(헤더+히어로+인기 패키지+검증 과정+신뢰+CTA+푸터) · 로그인 · 회원가입
- 고객: 둘러보기 · 패키지 상세와 검증 받기 · 내 검증서와 예약 · 물어보기 · 내 정보
- 임직원: '검증 라인' 콘솔 — 검증 컨설턴트(서명) · 품질감사(2차·감사 로그) · 고객상담(상담 연결) · 운영(추적·Gateway·A2A·거래·비용·품질·Lake)
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import httpx
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.append(str(Path(__file__).resolve().parent))   # 뒤에 붙여야 ui/app.py 가 app 패키지를 가리지 않는다

st.set_page_config(page_title="TRIPPICK · 떠나기 전에, 검증부터", page_icon=str(ROOT / "ui" / "assets" / "favicon.png"), layout="wide")
st.markdown(f"<style>{(Path(__file__).parent / 'theme.css').read_text(encoding='utf-8')}</style>", unsafe_allow_html=True)

from tp_client import API, AS_URL, CAPITAL_URL, INSURANCE_URL, init_state, ss  # noqa: E402


@st.cache_resource
def boot_api() -> str:
    """인가 서버·제휴사 2곳·API 가 없으면 uvicorn 자식 프로세스로 띄운다. /health 의 코드 해시가 같을 때만 기존 서버를 쓴다."""
    import signal
    import subprocess
    import time
    from urllib.parse import urlparse

    from app.buildsig import code_hash
    url = urlparse(API)
    if url.hostname not in ("localhost", "127.0.0.1") or os.getenv("TRIP_NO_SPAWN"):
        return "external"
    mine = code_hash(ROOT)

    def build_of(u: str) -> str | None:
        try:
            r = httpx.get(f"{u}/health", timeout=1.5).json()
            return r.get("build", "partner" if "partner" in r else None)
        except (httpx.HTTPError, ValueError):
            return None

    def kill_port(port: int) -> None:
        if os.name == "nt":
            out = subprocess.run(["netstat", "-ano"], capture_output=True, text=True).stdout
            for line in out.splitlines():
                if f":{port} " in line and "LISTENING" in line:
                    subprocess.run(["taskkill", "/PID", line.split()[-1], "/F", "/T"], capture_output=True)
            return
        inodes = set()
        for proto in ("/proc/net/tcp", "/proc/net/tcp6"):
            try:
                for line in Path(proto).read_text().splitlines()[1:]:
                    p = line.split()
                    if p[3] == "0A" and int(p[1].split(":")[1], 16) == port:
                        inodes.add(f"socket:[{p[9]}]")
            except OSError:
                pass
        for proc in Path("/proc").iterdir():
            if proc.name.isdigit():
                try:
                    if any(os.readlink(fd) in inodes for fd in (proc / "fd").iterdir()):
                        os.kill(int(proc.name), signal.SIGTERM)
                except OSError:
                    continue

    targets = [("app.security.aserver:app", AS_URL), ("app.a2a.partners:capital_app", CAPITAL_URL),
               ("app.a2a.partners:insurance_app", INSURANCE_URL), ("app.main:app", API)]
    builds = {u: build_of(u) for _, u in targets}
    if builds[API] == mine and builds[AS_URL] == mine and builds[CAPITAL_URL] and builds[INSURANCE_URL]:
        return "already-running"
    for u, b in builds.items():
        if b is not None:
            kill_port(urlparse(u).port)
    time.sleep(1.0)
    env = dict(os.environ)
    try:
        for key in ("GEMINI_API_KEY", "OPENAI_API_KEY", "REDIS_URL"):
            if key not in env and st.secrets.get(key):
                env[key] = str(st.secrets[key])
    except Exception:
        pass
    env["API_PORT"] = str(url.port)
    log = open(ROOT / ".api_boot.log", "ab")
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    for target, u in targets:
        subprocess.Popen([sys.executable, "-m", "uvicorn", target, "--host", "127.0.0.1", "--port", str(urlparse(u).port)],
                         cwd=str(ROOT), stdout=log, stderr=log, creationflags=flags, env=env)
    for _ in range(360):
        if build_of(API) == mine and build_of(AS_URL) == mine and build_of(CAPITAL_URL) and build_of(INSURANCE_URL):
            return "spawned"
        time.sleep(0.25)
    return "failed"


BOOT = boot_api()
init_state()

# ======================================================================= 라우팅
import tp_public  # noqa: E402

if not ss.token:
    if ss.get("page") == "login":
        tp_public.login_page()
    elif ss.get("page") == "signup":
        tp_public.signup_page()
    else:
        tp_public.landing_page()
elif ss.user["role"] == "customer":
    import tp_customer
    tp_customer.customer_view()
else:
    import tp_staff
    tp_staff.staff_view()
