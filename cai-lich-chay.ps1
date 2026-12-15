# Registers (or updates) the daily Windows scheduled task for the YouTube factory.
# Usage: powershell -ExecutionPolicy Bypass -File cai-lich-chay.ps1 [-Time 05:00]
param([string]$Time = "05:00")

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
New-Item -ItemType Directory -Force -Path (Join-Path $root "data\logs") | Out-Null
$action = New-ScheduledTaskAction -Execute (Join-Path $root "chay-hang-ngay.bat") -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -Daily -At $Time
# StartWhenAvailable: run as soon as possible if the PC was off or asleep at the scheduled time.
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -WakeToRun -ExecutionTimeLimit (New-TimeSpan -Hours 6) `
    -RestartCount 2 -RestartInterval (New-TimeSpan -Minutes 30)
Register-ScheduledTask -TaskName "YouTubeFactoryDaily" -Action $action -Trigger $trigger -Settings $settings `
    -Description "Daily video production and upload" -Force | Out-Null
Get-ScheduledTask -TaskName "YouTubeFactoryDaily" | Select-Object TaskName, State
