@echo off
REM Dev mode: backend (8765, auto-reload) + Vite (5173). Open http://localhost:5173
cd /d %~dp0
if not exist backend\.env copy backend\.env.example backend\.env >nul
start "ShopFilm backend" cmd /k "cd /d %~dp0backend && uv sync && .venv\Scripts\python -m uvicorn app.main:app --host 0.0.0.0 --port 8765 --reload"
start "ShopFilm frontend" cmd /k "cd /d %~dp0frontend && npm install && npm run dev"
