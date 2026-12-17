<#
Install-Task.ps1 - schedule the MedLookup monitor in Task Scheduler's \Rankd\ folder.

    powershell -ExecutionPolicy Bypass -File .\Install-Task.ps1            preview, changes nothing
    powershell -ExecutionPolicy Bypass -File .\Install-Task.ps1 -Apply     create (or update) the task

The task runs every other week through the suite's job runner (core\run.py), so its result
shows in the launcher and the morning digest's task check, like every other job:

    pythonw.exe -m core.run --name medlookup-monitor --timeout 120 "<this folder>\monitor.py" --profile own
    Start in: the rankd-suite folder

It runs only while you're signed in to Windows, because the report email and the WordPress
login come from your Windows account (Credential Manager and the encrypted Google sign-in).
"Run task as soon as possible after a scheduled start is missed" is on, so a Monday when the
PC was off or signed out runs at the next sign-in.
#>
param(
    [switch]$Apply,
    [string]$SuiteDir = (Join-Path $env:USERPROFILE 'Documents\GitHub\rankd-suite'),
    [string]$Pythonw = (Join-Path $env:LOCALAPPDATA 'Python\pythoncore-3.14-64\pythonw.exe'),
    [ValidateSet('Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday')]
    [string]$Day = 'Monday',
    [string]$At = '10:00'
)

$ErrorActionPreference = 'Stop'
$TaskPath = '\Rankd\'
$TaskName = 'MedLookup monitor'
$Monitor = Join-Path $PSScriptRoot 'monitor.py'

$problems = @()
if (-not (Test-Path (Join-Path $SuiteDir 'core\run.py'))) { $problems += "The suite isn't at $SuiteDir (use -SuiteDir)." }
if (-not (Test-Path $Pythonw)) { $problems += "pythonw.exe isn't at $Pythonw (use -Pythonw)." }
if (-not (Test-Path $Monitor)) { $problems += "monitor.py isn't next to this script." }
if ($problems) {
    $problems | ForEach-Object { Write-Host "  $_" -ForegroundColor Red }
    exit 1
}

$arguments = "-m core.run --name medlookup-monitor --timeout 120 `"$Monitor`" --profile own"
$existing = Get-ScheduledTask -TaskPath $TaskPath -TaskName $TaskName -ErrorAction SilentlyContinue

Write-Host ''
Write-Host "Task:      $TaskPath$TaskName $(if ($existing) { '(exists: will be updated)' } else { '(new)' })"
Write-Host "Runs:      every 2 weeks on $Day at $At, while signed in; catches up if missed"
Write-Host "Program:   $Pythonw"
Write-Host "Arguments: $arguments"
Write-Host "Start in:  $SuiteDir"
Write-Host ''

if (-not $Apply) {
    Write-Host 'Preview only. Run again with -Apply to create it.' -ForegroundColor Yellow
    exit 0
}

$action = New-ScheduledTaskAction -Execute $Pythonw -Argument $arguments -WorkingDirectory $SuiteDir
$trigger = New-ScheduledTaskTrigger -Weekly -WeeksInterval 2 -DaysOfWeek $Day -At $At
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Hours 3) `
    -MultipleInstances IgnoreNew

Register-ScheduledTask -TaskPath $TaskPath -TaskName $TaskName -Action $action -Trigger $trigger `
    -Principal $principal -Settings $settings `
    -Description 'MedLookup data monitor: biweekly report on LatAmMeds drug data (medlookup-data-monitor repo).' `
    -Force | Out-Null

Write-Host "Created $TaskPath$TaskName." -ForegroundColor Green
Write-Host 'To run it now: Start-ScheduledTask -TaskPath "\Rankd\" -TaskName "MedLookup monitor"'
