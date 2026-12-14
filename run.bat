@echo off
setlocal
cd /d "%~dp0"

set "PYEXE=python"
python -c "import numpy" >nul 2>&1 && goto run

set "PYEXE=C:\Users\Administrator\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe"
if exist "%PYEXE%" goto run

echo.
echo [ERROR] Python with numpy was not found.
echo Install Python 3.8+ first, then run:
echo     python -m pip install numpy
echo.
pause
exit /b 1

:run
echo ============================================
echo  DeepSeek Logistics Platform
echo ============================================
echo  Open in browser: http://127.0.0.1:8080
echo  Press Ctrl+C to stop the server.
echo --------------------------------------------
"%PYEXE%" app.py 8080
pause
