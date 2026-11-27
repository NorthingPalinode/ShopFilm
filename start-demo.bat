@echo off
REM Demo mode: build the frontend once, serve everything from the backend. Open http://localhost:8765
cd /d %~dp0
if not exist backend\.env copy backend\.env.example backend\.env >nul
cd frontend && call npm install && call npm run build && cd ..
cd backend && uv sync && .venv\Scripts\python -m uvicorn app.main:app --host 0.0.0.0 --port 8765
