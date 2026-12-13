# Registers the bot and portal to start when Windows starts, before anyone
# signs in, with no 3-day time limit, and restarts them if they stop.
# Run through 4_autostart.bat (as administrator).
$ErrorActionPreference = "Stop"
$root = (Resolve-Path "$PSScriptRoot\..\..").Path

$settings = New-ScheduledTaskSettingsSet `
    -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
$trigger = New-ScheduledTaskTrigger -AtStartup
$trigger.Delay = "PT1M"     # give the network a minute to come up
# S4U: runs whether or not anyone is signed in, without storing a password
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" `
    -LogonType S4U -RunLevel Limited

$tasks = @{ "TradingBot" = "start_bot.bat"; "TradingPortal" = "start_portal.bat" }
foreach ($name in $tasks.Keys) {
    $action = New-ScheduledTaskAction -Execute "cmd.exe" `
        -Argument "/c `"$PSScriptRoot\$($tasks[$name])`"" -WorkingDirectory $root
    Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger `
        -Settings $settings -Principal $principal -Force | Out-Null
    Start-ScheduledTask -TaskName $name
    Write-Host "  $name registered and started"
}
Write-Host ""
Write-Host "Done. Bot and portal now start by themselves 1 minute after Windows starts."
Write-Host "They run hidden; check them in the portal or in trader.log."
