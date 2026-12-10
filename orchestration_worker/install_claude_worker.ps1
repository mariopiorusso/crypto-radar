param(
    [ValidateRange(5,60)][int]$EveryMinutes = 15,
    [string]$Python = (Join-Path (Split-Path $PSScriptRoot -Parent) '.venv\Scripts\pythonw.exe'),
    [string]$ClaudeExecutable = ''
)
$ErrorActionPreference = 'Stop'
$workerRoot = $PSScriptRoot
$script = Join-Path $workerRoot 'claude_worker.py'
foreach ($required in @($Python, $script, (Join-Path (Split-Path $workerRoot -Parent) '.env'))) {
    if (-not (Test-Path -LiteralPath $required)) { throw "Complete setup first; missing $required" }
}
if ($ClaudeExecutable) {
    if (-not (Test-Path -LiteralPath $ClaudeExecutable)) { throw "Claude Code not found at $ClaudeExecutable" }
    [Environment]::SetEnvironmentVariable('CLAUDE_EXECUTABLE', $ClaudeExecutable, 'User')
}
# Runs as the signed-in user so Claude Code and Git Credential Manager use their existing logins.
# It does not start, stop or change any scanner, relay or report task.
$name = 'Crypto Radar - Claude Worker'
$identity = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$principal = New-ScheduledTaskPrincipal -UserId $identity -LogonType Interactive -RunLevel Limited
$action = New-ScheduledTaskAction -Execute $Python -Argument ('-B "' + $script + '"') -WorkingDirectory $workerRoot
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes $EveryMinutes)
$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -StartWhenAvailable `
    -ExecutionTimeLimit (New-TimeSpan -Hours 2) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Principal $principal -Settings $settings `
    -Description 'Claims the next READY task in the Agent Worker Queue workbook, codes it with Claude Code and opens a PR.' -Force | Out-Null
Write-Output "Installed '$name', every $EveryMinutes minutes while this Windows user is signed in. Logs: $workerRoot\logs\claude-worker.jsonl"
Write-Output "Disable with: Disable-ScheduledTask -TaskName '$name'"
