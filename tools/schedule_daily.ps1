<#
Register (or remove) the daily Finances sync in Windows Task Scheduler.

  powershell -File tools\schedule_daily.ps1            # create or replace the task
  powershell -File tools\schedule_daily.ps1 -Remove    # delete it
  powershell -File tools\schedule_daily.ps1 -Python C:\path\to\python.exe   # if your env lives elsewhere

Runs `simplefin_sync.py daily` at 06:17 (SimpleFIN asks clients to avoid the top of the hour).
It runs only while you are signed in, which lets alerts appear as Windows notifications.
If the PC was off at 06:17 it runs as soon as possible afterwards.
#>
param([string]$Time = "06:17", [switch]$Remove,
       [string]$Python = "$env:USERPROFILE\anaconda3\envs\finances\python.exe")
$ErrorActionPreference = "Stop"

$name = "Finances daily sync"
if ($Remove) {
    Unregister-ScheduledTask -TaskName $name -Confirm:$false
    Write-Host "Removed '$name'."
    return
}

$repo = Split-Path -Parent $PSScriptRoot
$python = $Python
if (-not (Test-Path $python)) { throw "Python not found at $python" }

$action = New-ScheduledTaskAction -Execute $python -Argument "simplefin_sync.py daily" -WorkingDirectory $repo
$trigger = New-ScheduledTaskTrigger -Daily -At $Time
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 30)
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Settings $settings `
    -Principal $principal -Description "Pull the last 7 days from SimpleFIN into the Finances database." -Force | Out-Null
Write-Host "Registered '$name' daily at $Time. Check it with: python simplefin_sync.py status"
