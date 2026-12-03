# Registers a Windows scheduled task that runs run_daily.cmd every day at 08:00.
# If the machine is off at 08:00, it runs at the next opportunity.
# Usage (PowerShell):  powershell -ExecutionPolicy Bypass -File install_schedule.ps1
# Remove:              Unregister-ScheduledTask -TaskName "News Signals daily" -Confirm:$false

$repo = Split-Path -Parent $MyInvocation.MyCommand.Path
$cmd = Join-Path $repo "run_daily.cmd"

$action = New-ScheduledTaskAction -Execute "cmd.exe" -Argument "/c `"`"$cmd`"`"" -WorkingDirectory $repo
$trigger = New-ScheduledTaskTrigger -Daily -At 8:00am
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -RunOnlyIfNetworkAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 30)

Register-ScheduledTask -TaskName "News Signals daily" -Action $action -Trigger $trigger -Settings $settings `
    -Description "Fetch business news signals and push them to the Google Sheet" -Force | Out-Null

$info = Get-ScheduledTaskInfo -TaskName "News Signals daily"
Write-Host "Scheduled. Next run: $($info.NextRunTime)"
