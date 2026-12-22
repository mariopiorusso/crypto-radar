# DEV-028: register the Binance flow collector as a Windows scheduled task. The OWNER runs this; workers never do.
#
#   Install (no admin; runs as you, starts at logon):   .\scripts\install_dev028_collector.ps1
#   Install (admin; LOCAL SERVICE, starts at boot and at logon, also while nobody is logged on):
#                                                        .\scripts\install_dev028_collector.ps1 -AtBoot
#   Disable (stop + keep the task registered):           .\scripts\install_dev028_collector.ps1 -Disable
#   Re-enable a disabled task:                           .\scripts\install_dev028_collector.ps1 -Enable
#   Uninstall (stop + remove the task; data is kept):    .\scripts\install_dev028_collector.ps1 -Uninstall
#
# Read-only public market data: no API keys, no orders. The scanner and its tasks are not touched.
param(
    [switch]$AtBoot,
    [switch]$Disable,
    [switch]$Enable,
    [switch]$Uninstall,
    [switch]$NoStart,
    [string]$Root = 'C:\crypto-radar',
    [string]$Out = 'C:\crypto-radar-data\dev028'
)
$ErrorActionPreference = 'Stop'
$flowName = 'Crypto Radar - Flow Collector'

if ($Uninstall -or $Disable -or $Enable) {
    $flowTask = Get-ScheduledTask -TaskName $flowName -ErrorAction SilentlyContinue
    if (-not $flowTask) { Write-Host "Task '$flowName' is not registered."; exit 0 }
    if ($Enable) {
        Enable-ScheduledTask -TaskName $flowName | Out-Null
        if (-not $NoStart) { Start-ScheduledTask -TaskName $flowName }
        Write-Host "Enabled '$flowName'."
        exit 0
    }
    Stop-ScheduledTask -TaskName $flowName -ErrorAction SilentlyContinue
    if ($Uninstall) {
        Unregister-ScheduledTask -TaskName $flowName -Confirm:$false
        Write-Host "Removed '$flowName'. Collected data stays in $Out."
    } else {
        Disable-ScheduledTask -TaskName $flowName | Out-Null
        Write-Host "Disabled '$flowName'. Re-enable with -Enable."
    }
    exit 0
}

$flowPython = Join-Path $Root '.venv\Scripts\python.exe'
$flowPythonw = Join-Path $Root '.venv\Scripts\pythonw.exe'  # no console window that can be closed by accident
$flowScript = Join-Path $Root 'scripts\dev028_flow_collector.py'
foreach ($flowPath in @($flowPython, $flowPythonw, $flowScript, (Join-Path $Root 'research\dev028\universe.json'))) {
    if (-not (Test-Path -LiteralPath $flowPath)) { throw "Missing: $flowPath" }
}
New-Item -ItemType Directory -Force -Path $Out | Out-Null
$flowDrive = (Get-Item -LiteralPath $Out).PSDrive
if ($flowDrive -and $flowDrive.Free -lt 5GB) { throw "Less than 5 GB free on $($flowDrive.Name): the collector would refuse to write." }

$flowAction = New-ScheduledTaskAction -Execute $flowPythonw `
    -Argument "-B `"$flowScript`" --out `"$Out`"" -WorkingDirectory $Root
# Restart on failure: every minute, practically unlimited. No time limit. One instance only (the collector also
# holds a lock file in the output folder).
$flowSettings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -StartWhenAvailable `
    -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) `
    -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
$flowIdentity = [Security.Principal.WindowsIdentity]::GetCurrent()
# Watchdog: Windows does not restart a task that ended by Ctrl+C or a closed window (2026-12-21: 24 h of data lost).
# Starting it again every 5 minutes is a no-op while it runs (IgnoreNew + lock file).
$flowWatchdog = New-ScheduledTaskTrigger -Once -At (Get-Date) -RepetitionInterval (New-TimeSpan -Minutes 5)

if ($AtBoot) {
    $flowAdmin = [Security.Principal.WindowsPrincipal]::new($flowIdentity)
    if (-not $flowAdmin.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw 'A boot trigger needs an administrator PowerShell. Without -AtBoot no admin is needed (logon only).'
    }
    $flowRuntime = (& $flowPython -B -c 'import sys; print(sys.base_prefix)').Trim()
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $flowRuntime)) { throw 'Cannot locate the Python runtime.' }
    # LOCAL SERVICE: read code and runtime, write only the output folder.
    foreach ($flowRead in @($Root, $flowRuntime)) {
        & icacls.exe $flowRead /grant '*S-1-5-19:(OI)(CI)RX' | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "Cannot grant read access: $flowRead" }
    }
    & icacls.exe $Out /grant '*S-1-5-19:(OI)(CI)M' | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "Cannot grant write access: $Out" }
    $flowPrincipal = New-ScheduledTaskPrincipal -UserId 'S-1-5-19' -LogonType ServiceAccount -RunLevel Limited
    $flowBoot = New-ScheduledTaskTrigger -AtStartup
    $flowBoot.Delay = 'PT2M'
    $flowTriggers = @($flowBoot, (New-ScheduledTaskTrigger -AtLogOn), $flowWatchdog)
} else {
    $flowPrincipal = New-ScheduledTaskPrincipal -UserId $flowIdentity.Name -LogonType Interactive -RunLevel Limited
    $flowLogon = New-ScheduledTaskTrigger -AtLogOn -User $flowIdentity.Name
    $flowLogon.Delay = 'PT1M'
    $flowTriggers = @($flowLogon, $flowWatchdog)
}

Register-ScheduledTask -TaskName $flowName -Action $flowAction -Trigger $flowTriggers -Settings $flowSettings `
    -Principal $flowPrincipal -Force `
    -Description 'DEV-028: hourly Binance USD-M liquidation and taker-flow aggregates (public data, read-only).' |
    Out-Null
if (-not $NoStart) { Start-ScheduledTask -TaskName $flowName }
$flowInfo = Get-ScheduledTaskInfo -TaskName $flowName
Write-Host "Registered '$flowName' (boot trigger: $([bool]$AtBoot)); output $Out; last result $($flowInfo.LastTaskResult)."
Write-Host "Health: & '$flowPython' -B '$(Join-Path $Root 'scripts\dev028_health.py')' --out '$Out'"
