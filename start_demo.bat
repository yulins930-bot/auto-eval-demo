@echo off
setlocal EnableExtensions
cd /d "%~dp0demo"

set "PYEXE=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if exist "%PYEXE%" goto :run

where py >nul 2>&1 && (
  py -3.12 -c "import sys" >nul 2>&1 && goto :run_py
)

where python >nul 2>&1 && (
  set "PYEXE=python"
  goto :run
)

echo [ERROR] Python not found. Install Python 3.12, for example:
echo   winget install Python.Python.3.12 --source winget
echo Or download from https://www.python.org/downloads/ and check "Add to PATH"
pause
exit /b 1

:run_py
echo Installing dependencies (first run may take a while)...
py -3.12 -m pip install -r requirements-demo.txt -q
if errorlevel 1 goto :pip_fail
goto :serve_py

:run
echo Installing dependencies (first run may take a while)...
"%PYEXE%" -m pip install -r requirements-demo.txt -q
if errorlevel 1 goto :pip_fail
goto :serve

:pip_fail
echo [ERROR] Failed to install dependencies
pause
exit /b 1

:serve
echo.
echo ========================================
echo   Batch platform - local web UI
echo   Open in browser: http://127.0.0.1:5050
echo ========================================
echo   Press Ctrl+C to stop the server
echo.
"%PYEXE%" app.py
pause
exit /b 0

:serve_py
echo.
echo ========================================
echo   Batch platform - local web UI
echo   Open in browser: http://127.0.0.1:5050
echo ========================================
echo   Press Ctrl+C to stop the server
echo.
py -3.12 app.py
pause
exit /b 0
