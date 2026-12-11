@echo off
rem Starts bot + portal automatically every time you sign in to Windows.
cd /d "%~dp0"
schtasks /create /f /tn "TradingBot" /sc onlogon /delay 0001:00 /tr "\"%~dp0start_bot.bat\"" && ^
schtasks /create /f /tn "TradingPortal" /sc onlogon /delay 0001:00 /tr "\"%~dp0start_portal.bat\"" && ^
echo Auto-start is on. Bot and portal will start 1 minute after you sign in.
pause
