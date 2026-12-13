@echo off
rem Stops the bot and portal and removes auto-start. Run as administrator.
schtasks /end /tn TradingBot >nul 2>&1
schtasks /end /tn TradingPortal >nul 2>&1
schtasks /delete /f /tn TradingBot
schtasks /delete /f /tn TradingPortal
echo Auto-start removed.
pause
