param(
    [ValidateRange(5,60)][int]$EveryMinutes = 15,
    [string]$Python = 'C:\crypto-radar\.venv\Scripts\pythonw.exe',
    [string]$DotEnv = 'C:\crypto-radar\.env',
    [string]$ClaudeExecutable = (Join-Path $env:USERPROFILE '.local\bin\claude.exe')
)
$ErrorActionPreference = 'Stop'
# Run this from a dedicated clone (e.g. C:\crypto-radar-worker), not the scanner checkout:
# task worktrees are created from the clone that holds this script.
$workerRoot = $PSScriptRoot
$script = Join-Path $workerRoot 'claude_worker.py'
foreach ($required in @($Python, $script, $DotEnv, $ClaudeExecutable)) {
    if (-not (Test-Path -LiteralPath $required)) { throw "Complete setup first; missing $required" }
}
# Runs as the signed-in user so Claude Code and Git Credential Manager use their existing logins.
# It does not start, stop or change any scanner, relay or report task.
$name = 'Crypto Radar - Claude Worker'
$identity = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$principal = New-ScheduledTaskPrincipal -UserId $identity -LogonType Interactive -RunLevel Limited
$arguments = '-B "' + $script + '" --dotenv "' + $DotEnv + '" --claude "' + $ClaudeExecutable + '"'
$action = New-ScheduledTaskAction -Execute $Python -Argument $arguments -WorkingDirectory $workerRoot
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes $EveryMinutes)
$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -StartWhenAvailable `
    -ExecutionTimeLimit (New-TimeSpan -Hours 2) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Principal $principal -Settings $settings `
    -Description 'Claims the next READY task in the Agent Worker Queue workbook, codes it with Claude Code and opens a PR.' -Force | Out-Null
Write-Output "Installed '$name', every $EveryMinutes minutes while this Windows user is signed in. Logs: $workerRoot\logs\claude-worker.jsonl"
Write-Output "Disable with: Disable-ScheduledTask -TaskName '$name'"
