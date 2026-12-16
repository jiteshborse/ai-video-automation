<#
.SYNOPSIS
Stops & disables daily Windows Scheduled Tasks for AI Shorts Studio (Manual Mode).
#>
$ErrorActionPreference = "Continue"
$tasks = @("AI-Shorts-Daily-Produce", "AI-Shorts-YouTube-Publish", "AI-Shorts-Publish-Retry")

foreach ($t in $tasks) {
    $existing = Get-ScheduledTask -TaskName $t -ErrorAction SilentlyContinue
    if ($null -ne $existing) {
        Disable-ScheduledTask -TaskName $t | Out-Null
        Write-Host "Disabled scheduled task: $t" -ForegroundColor Yellow
    } else {
        Write-Host "Scheduled task not found (already removed): $t" -ForegroundColor DarkGray
    }
}

& "D:\AI-Shorts-Studio\.venv\Scripts\python.exe" -c "from studio.history import HistoryStore; HistoryStore().set_paused(True, 'Manual mode: daily auto-generation and auto-YouTube upload disabled')"
Write-Host "Daily automation paused in SQLite (Manual generation & manual YouTube upload active)." -ForegroundColor Green
