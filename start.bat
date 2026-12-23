@echo off
cd /d "%~dp0"
py -3 -c "" >nul 2>nul && (py -3 web.py & goto end)
python -c "" >nul 2>nul && (python web.py & goto end)
echo Python is not installed. Run this command, then start this file again:
echo   winget install -e --id Python.Python.3.13
:end
pause
