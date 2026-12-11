@echo off
rem Creates the portal logins (viewer + admin with authenticator app).
cd /d "%~dp0\..\.."
venv\Scripts\python -m tools.admin_setup
pause
