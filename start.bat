@echo off
title PhoneFarm
cd /d "%~dp0"
if not exist "venv\Scripts\python.exe" (
    echo Setting up PhoneFarm for the first time. This takes a minute...
    python -m venv venv || goto :failed
    "venv\Scripts\python.exe" -m pip install -q -r requirements.txt || goto :failed
)
"venv\Scripts\python.exe" main.py %*
pause
exit /b

:failed
echo.
echo Setup failed. Install Python 3.10 or newer from python.org, then try again.
pause
