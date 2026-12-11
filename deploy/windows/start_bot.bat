@echo off
rem Runs the bot in paper-live mode and restarts it if it ever stops.
cd /d "%~dp0\..\.."
title Trading bot
:loop
echo [%date% %time%] starting bot...
venv\Scripts\python run.py --paperlive
echo [%date% %time%] bot stopped, restarting in 30 seconds (close this window to stop)
timeout /t 30 /nobreak >nul
goto loop
