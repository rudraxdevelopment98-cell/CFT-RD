@echo off
rem Runs the portal on http://127.0.0.1:8080 and restarts it if it stops.
cd /d "%~dp0\..\.."
title Trading portal
:loop
venv\Scripts\python -m portal
echo [%date% %time%] portal stopped, restarting in 10 seconds
ping -n 11 127.0.0.1 >nul
goto loop
