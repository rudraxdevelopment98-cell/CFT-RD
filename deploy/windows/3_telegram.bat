@echo off
rem Connects Telegram alerts (needs the token from @BotFather).
cd /d "%~dp0\..\.."
venv\Scripts\python -m tools.telegram_setup
pause
