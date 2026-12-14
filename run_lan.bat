@echo off
setlocal
cd /d "%~dp0"

set "PYEXE=python"
python -c "import numpy" >nul 2>&1 && goto run

set "PYEXE=C:\Users\Administrator\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe"
if exist "%PYEXE%" goto run

echo [ERROR] Python with numpy was not found. Run: python -m pip install numpy
pause
exit /b 1

:run
echo ============================================
echo  LAN mode: other devices on the same Wi-Fi
echo ============================================
echo  Find your IPv4 address:  ipconfig
echo  Then open:  http://YOUR-IP:8080
echo  Press Ctrl+C to stop.
echo --------------------------------------------
"%PYEXE%" app.py 8080 0.0.0.0
pause
