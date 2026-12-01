$ErrorActionPreference = 'Stop'

$root = Split-Path -Parent $PSScriptRoot
$pidFile = Join-Path $root 'run\mineru.pid'
$urlFile = Join-Path $root 'run\mineru.url'
$taskCenterPidFile = Join-Path $root 'run\task-center.pid'
$taskCenterUrlFile = Join-Path $root 'run\task-center.url'

$trackedId = 0
if (Test-Path -LiteralPath $pidFile) {
    [void][int]::TryParse((Get-Content -LiteralPath $pidFile -Raw).Trim(), [ref]$trackedId)
    if ($trackedId -le 0) {
        Remove-Item -LiteralPath $pidFile -Force
    }
}

$targets = [System.Collections.Generic.List[int]]::new()
$processes = Get-Process -ErrorAction SilentlyContinue | Where-Object {
    $_.Path -and $_.Path.StartsWith($root, [System.StringComparison]::OrdinalIgnoreCase)
}
foreach ($process in $processes) {
    $targets.Add([int]$process.Id)
}

try {
    $cimProcesses = Get-CimInstance Win32_Process
    $appProcesses = $cimProcesses | Where-Object {
        $_.ExecutablePath -and $_.ExecutablePath.StartsWith($root, [System.StringComparison]::OrdinalIgnoreCase)
    }
    foreach ($process in $appProcesses) {
        $targets.Add([int]$process.ProcessId)
    }
}
catch {
    $fallbackProcess = if ($trackedId -gt 0) {
        Get-Process -Id $trackedId -ErrorAction SilentlyContinue
    }
    else {
        $null
    }
    if ($fallbackProcess) {
        try {
            if ($fallbackProcess.Path.StartsWith($root, [System.StringComparison]::OrdinalIgnoreCase)) {
                $targets.Add($trackedId)
            }
        }
        catch {
            # Leave an unverifiable process untouched.
        }
    }
}

if ($targets.Count -eq 0) {
    Remove-Item -LiteralPath $pidFile -Force -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $urlFile -Force -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $taskCenterPidFile -Force -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $taskCenterUrlFile -Force -ErrorAction SilentlyContinue
    Write-Host 'No MinerU project processes are running.'
    exit 0
}

foreach ($targetId in ($targets | Sort-Object -Descending -Unique)) {
    try {
        Stop-Process -Id $targetId -Force -ErrorAction Stop
        Write-Host "Stopped process $targetId"
    }
    catch {
        Write-Warning "Could not stop process ${targetId}: $($_.Exception.Message)"
    }
}

Remove-Item -LiteralPath $pidFile -Force -ErrorAction SilentlyContinue
Remove-Item -LiteralPath $urlFile -Force -ErrorAction SilentlyContinue
Remove-Item -LiteralPath $taskCenterPidFile -Force -ErrorAction SilentlyContinue
Remove-Item -LiteralPath $taskCenterUrlFile -Force -ErrorAction SilentlyContinue
Write-Host 'MinerU stopped.'
