@echo off
rem One-time setup: creates a private Python environment and installs the bot.
cd /d "%~dp0\..\.."
echo === Trading bot setup ===

rem Find Python. A window opened before Python was installed may not see it on
rem PATH, so also try the "py" launcher and the default install folders.
set "PY="
py -3 --version >nul 2>nul && set "PY=py -3"
if not defined PY if exist "%LocalAppData%\Programs\Python\Python312\python.exe" set "PY="%LocalAppData%\Programs\Python\Python312\python.exe""
if not defined PY if exist "%ProgramFiles%\Python312\python.exe" set "PY="%ProgramFiles%\Python312\python.exe""
if not defined PY python --version >nul 2>nul && set "PY=python"
if not defined PY (
  echo Python not found. Restart the laptop and run this again.
  echo If it still fails, send Claude a screenshot of this window.
  pause & exit /b 1
)
echo Using Python: %PY%

if not exist venv (
  echo Creating Python environment...
  %PY% -m venv venv || (echo Could not create the environment. & pause & exit /b 1)
)
echo Installing libraries (takes a few minutes)...
venv\Scripts\python -m pip install --upgrade pip
venv\Scripts\python -m pip install -r requirements.txt || (echo Install failed. Send Claude a screenshot. & pause & exit /b 1)
if not exist .env copy .env.example .env >nul
echo.
echo Setup done. Next: run 2_portal_login.bat
pause
