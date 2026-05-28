@echo off
setlocal EnableExtensions
echo.
echo [NOTE] For daily use, run start_demo.bat (http://127.0.0.1:5050)
echo        This script starts the backend draft (8000/8080), not the demo UI.
echo.
pause
cd /d "%~dp0backend"
start "API Server" python main.py
timeout /t 2 /nobreak >nul
start "Frontend" python -m http.server 8080 --directory frontend
echo Frontend: http://localhost:8080  API: http://localhost:8000/docs
pause
