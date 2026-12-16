<#
.SYNOPSIS
Registers Windows Task Scheduler jobs for AI Shorts Studio (Asia/Kolkata schedule).
Uploads directly to YouTube (--confirm-publish) by default; pass -DryRun to test without uploading.
#>
param(
    [switch]$DryRun,
    [ValidateSet("private", "unlisted", "public")]
    [string]$Privacy = "public"
)

$ErrorActionPreference = "Stop"
$PythonExe = "D:\AI-Shorts-Studio\.venv\Scripts\python.exe"
$WorkDir = "D:\AI-Shorts-Studio"

if (-not (Test-Path $PythonExe)) {
    throw "Virtual environment python not found at $PythonExe"
}

$Settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Hours 1)

# 1. Daily 09:00 AM IST Production
$ProduceAction = New-ScheduledTaskAction `
    -Execute $PythonExe `
    -Argument "-m studio.cli daily-produce --live-research" `
    -WorkingDirectory $WorkDir
$ProduceTrigger = New-ScheduledTaskTrigger -Daily -At 9:00AM

Register-ScheduledTask `
    -TaskName "AI-Shorts-Daily-Produce" `
    -Action $ProduceAction `
    -Trigger $ProduceTrigger `
    -Settings $Settings `
    -Description "Generates one unique 25-30s Short, validates audio/subtitles/visuals, exports IG manual bundle, and queues for YouTube." `
    -Force | Out-Null

# 2. Daily 02:30 PM IST YouTube Publish (direct live upload unless -DryRun)
$PubFlag = if ($DryRun) { "--dry-run --privacy $Privacy" } else { "--confirm-publish --privacy $Privacy" }
$PublishAction = New-ScheduledTaskAction `
    -Execute $PythonExe `
    -Argument "-m studio.cli publish-queue $PubFlag" `
    -WorkingDirectory $WorkDir
$PublishTrigger = New-ScheduledTaskTrigger -Daily -At 2:30PM

Register-ScheduledTask `
    -TaskName "AI-Shorts-YouTube-Publish" `
    -Action $PublishAction `
    -Trigger $PublishTrigger `
    -Settings $Settings `
    -Description "Publishes queued YouTube Shorts at 2:30 PM IST with full Shorts title, description, tags, and hashtags." `
    -Force | Out-Null

# 3. Every 30 min Catch-Up & Retry when Laptop Comes Online
$RetryTrigger = New-ScheduledTaskTrigger -Once -At (Get-Date).Date `
    -RepetitionInterval (New-TimeSpan -Minutes 30) `
    -RepetitionDuration (New-TimeSpan -Days 3650)

Register-ScheduledTask `
    -TaskName "AI-Shorts-Publish-Retry" `
    -Action $PublishAction `
    -Trigger $RetryTrigger `
    -Settings $Settings `
    -Description "Retries YouTube queue items if laptop was offline or asleep at 2:30 PM IST." `
    -Force | Out-Null

$modeText = if ($DryRun) { "DRY-RUN" } else { "LIVE ($Privacy)" }
Write-Host "Registered 3 Windows Scheduled Tasks (mode: $modeText):" -ForegroundColor Green
Write-Host "  1. AI-Shorts-Daily-Produce   (Daily 09:00 AM)"
Write-Host "  2. AI-Shorts-YouTube-Publish (Daily 02:30 PM)"
Write-Host "  3. AI-Shorts-Publish-Retry   (Every 30 min catch-up/retry)"
