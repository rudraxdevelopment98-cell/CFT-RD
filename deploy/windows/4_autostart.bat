@echo off
rem Right-click this file and choose "Run as administrator".
net session >nul 2>&1 || (echo Please right-click 4_autostart.bat and choose "Run as administrator". & pause & exit /b 1)
echo Close any bot or portal windows you started by hand before continuing,
echo so two copies never run at once.
pause
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0autostart.ps1" || (echo Failed. Send Claude a screenshot. & pause & exit /b 1)
pause
