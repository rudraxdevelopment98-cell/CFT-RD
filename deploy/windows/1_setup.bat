@echo off
rem One-time setup: creates a private Python environment and installs the bot.
cd /d "%~dp0\..\.."
echo === Trading bot setup ===
where python >nul 2>nul || (echo Python not found. Install it first, then run this again. & pause & exit /b 1)
if not exist venv (
  echo Creating Python environment...
  python -m venv venv || (echo Could not create the environment. & pause & exit /b 1)
)
echo Installing libraries (takes a few minutes)...
venv\Scripts\python -m pip install --upgrade pip
venv\Scripts\python -m pip install -r requirements.txt || (echo Install failed. Send Claude a screenshot. & pause & exit /b 1)
if not exist .env copy .env.example .env >nul
echo.
echo Setup done. Next: run 2_portal_login.bat
pause
