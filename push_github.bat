@echo off
setlocal
cd /d "%~dp0"

echo ============================================
echo  Push to GitHub
echo  Repo: https://github.com/ws9178/logistics-platform
echo ============================================
echo.
echo If a window pops up:
echo   Username = your GitHub username
echo   Password = Personal Access Token (ghp_...)
echo.

git push -u origin main

echo.
echo Done. Press any key to close.
pause
