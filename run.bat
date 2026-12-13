@echo off
rem trippick: auth server (8051), partner A2A agents (8052/8053), API (8050), UI (8501)
cd /d %~dp0
if not exist .venv\Scripts\python.exe (
  echo [setup] creating .venv ...
  py -3.11 -m venv .venv
  set PYTHONUTF8=1
  .venv\Scripts\python -m pip install -r requirements.txt
)
if not exist eval\report.json .venv\Scripts\python -m eval.run_eval
start "trippick AUTH" cmd /k ".venv\Scripts\python -m uvicorn app.security.aserver:app --port 8051"
start "trippick CAPITAL" cmd /k ".venv\Scripts\python -m uvicorn app.a2a.partners:capital_app --port 8052"
start "trippick INSURANCE" cmd /k ".venv\Scripts\python -m uvicorn app.a2a.partners:insurance_app --port 8053"
timeout /t 3 >nul
start "trippick API" cmd /k ".venv\Scripts\python -m uvicorn app.main:app --port 8050"
timeout /t 5 >nul
start "trippick UI" cmd /k ".venv\Scripts\python -m streamlit run ui\app.py --server.port 8501"
timeout /t 4 >nul
start http://localhost:8501
