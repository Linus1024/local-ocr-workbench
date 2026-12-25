$ErrorActionPreference = 'Stop'

$root = Split-Path -Parent $PSScriptRoot
. (Join-Path $PSScriptRoot 'hardware-profile.ps1')
$python = Join-Path $root '.venv\Scripts\python.exe'
$runtimeRoot = Join-Path $root 'runtime\python'
$venvConfig = Join-Path $root '.venv\pyvenv.cfg'
$mineruKit = Join-Path $root '.venv\Scripts\mineru-kit.exe'
$mineruHome = Join-Path $root 'data\mineru-home'
$configPath = Join-Path $mineruHome 'config.yaml'
$modelDir = Join-Path $mineruHome 'models'
$outputDir = Join-Path $root 'output'
$logDir = Join-Path $root 'logs'
$runDir = Join-Path $root 'run'
$tempDir = Join-Path $root 'data\temp'
$pidFile = Join-Path $runDir 'mineru.pid'
$urlFile = Join-Path $runDir 'mineru.url'
$stdoutLog = Join-Path $logDir 'webui.out.log'
$stderrLog = Join-Path $logDir 'webui.err.log'
$taskCenterPidFile = Join-Path $runDir 'task-center.pid'
$taskCenterUrlFile = Join-Path $runDir 'task-center.url'
$taskCenterOutLog = Join-Path $logDir 'task-center.out.log'
$taskCenterErrLog = Join-Path $logDir 'task-center.err.log'
$taskCenterScript = Join-Path $root 'task-center\app.py'

$runtimeHome = $null
if (Test-Path -LiteralPath $runtimeRoot) {
    $runtimeCandidates = Get-ChildItem -LiteralPath $runtimeRoot -Directory -Filter 'cpython-3.12*-windows-x86_64-none' -ErrorAction SilentlyContinue |
        Where-Object { Test-Path -LiteralPath (Join-Path $_.FullName 'python.exe') } |
        Sort-Object {
            $versionText = $_.Name -replace '^cpython-', '' -replace '-windows-x86_64-none$', ''
            try { [version]$versionText } catch { [version]'0.0.0' }
        } -Descending
    if ($runtimeCandidates.Count -gt 0) {
        $runtimeHome = $runtimeCandidates[0].FullName
    }
}
if (-not $runtimeHome) {
    throw "Project Python runtime is missing. Restore a CPython 3.12 runtime under: $runtimeRoot"
}

foreach ($dir in @($mineruHome, $modelDir, $outputDir, $logDir, $runDir, $tempDir)) {
    New-Item -ItemType Directory -Force -Path $dir | Out-Null
}

if (-not (Test-Path -LiteralPath $python)) {
    throw "Project Python runtime is missing: $python"
}
if (-not (Test-Path -LiteralPath $mineruKit)) {
    throw "MinerU is not installed in the project environment: $mineruKit"
}
if (-not (Test-Path -LiteralPath $configPath)) {
    throw "MinerU config is missing: $configPath"
}
if (-not (Test-Path -LiteralPath $taskCenterScript)) {
    throw "Task center application is missing: $taskCenterScript"
}
if (Test-Path -LiteralPath $venvConfig) {
    $venvLines = Get-Content -LiteralPath $venvConfig -Encoding UTF8
    $expectedHome = "home = $runtimeHome"
    if (-not ($venvLines | Where-Object { $_ -ceq $expectedHome })) {
        $updatedLines = foreach ($line in $venvLines) {
            if ($line -match '^home\s*=') { $expectedHome } else { $line }
        }
        $utf8NoBom = [System.Text.UTF8Encoding]::new($false)
        [System.IO.File]::WriteAllLines($venvConfig, $updatedLines, $utf8NoBom)
        Write-Host 'Repaired the project-local Python path for the current folder.'
    }
}

try {
    & $python -c "import sys; print(sys.version_info[:3])" | Out-Null
}
catch {
    throw "Project Python cannot start. Runtime: $python. Base interpreter: $runtimeHome"
}
if ($LASTEXITCODE -ne 0) {
    throw "Project Python cannot start. Runtime: $python. Base interpreter: $runtimeHome"
}

$profileId = Get-ActiveProjectHardwareProfileId -Root $root
$profile = Import-ProjectHardwareProfile -Root $root -ProfileId $profileId
$gpus = @(Get-ActiveGpuInfo -Root $root -PythonPath $python)
$matchingGpus = @(Assert-ProfileMatchesDetectedHardware -Profile $profile -Gpus $gpus)

Set-ProjectHardwareEnvironment -Profile $profile -MineruHome $mineruHome -ConfigPath $configPath -TempDir $tempDir -Root $root
$env:GRADIO_ANALYTICS_ENABLED = 'False'
$env:NO_PROXY = '127.0.0.1,localhost'
$env:no_proxy = $env:NO_PROXY
$env:PYTHONUTF8 = '1'

Write-Host "Hardware profile: $profileId ($($profile.display_name))"

Write-Host 'Verifying runtime dependencies...'
$verifyScript = Join-Path $PSScriptRoot 'verify_runtime.py'
$runtimeJsonLines = & $python -X utf8 $verifyScript --profile $profileId
if ($LASTEXITCODE -ne 0) {
    $runtimeJsonLines | Out-Host
    throw "Runtime verification failed for hardware profile '$profileId'."
}
$runtimeVerification = ($runtimeJsonLines -join [Environment]::NewLine) | ConvertFrom-Json

$vulkanReport = $null
$probeScript = Join-Path $PSScriptRoot 'hardware_probe.py'
$probeArgs = @('-X', 'utf8', $probeScript, '--json')
if ($profileId -eq 'amd-windows') {
    $probeArgs = @('-X', 'utf8', $probeScript, '--require-vendor', 'amd', '--json')
}
$vulkanJsonLines = & $python @probeArgs
$probeExit = $LASTEXITCODE
try {
    $vulkanReport = ($vulkanJsonLines -join [Environment]::NewLine) | ConvertFrom-Json
}
catch {
    $vulkanReport = [pscustomobject]@{ vulkan_available = $false; devices = @(); error = $_.Exception.Message; ok = $false }
}
if ($profileId -eq 'amd-windows' -and ($probeExit -ne 0 -or -not $vulkanReport.ok)) {
    $vulkanJsonLines | Out-Host
    throw 'AMD hardware profile requires a Vulkan-capable AMD GPU. Update the AMD Adrenalin driver and retry.'
}

Write-Host 'Verifying local models...'
& $mineruKit models verify --tier standard --small-backend $profile.small_backend --vlm-engine $profile.vlm_engine | Out-Host
if ($LASTEXITCODE -ne 0) {
    throw 'Local Standard models are incomplete. The startup was cancelled.'
}

$hardwareStatus = [ordered]@{
    status = 'ready'
    profile = $profileId
    display_name = [string]$profile.display_name
    vendor = [string]$profile.vendor
    small_backend = [string]$profile.small_backend
    vlm_engine = [string]$profile.vlm_engine
    gpus = @($matchingGpus | ForEach-Object { $_.Name })
    runtime = $runtimeVerification.details
    vulkan = $vulkanReport
    models_verified = $true
    updated_at = (Get-Date).ToString('o')
}
$hardwareStatusPath = Join-Path $runDir 'hardware-status.json'
$hardwareStatusJson = $hardwareStatus | ConvertTo-Json -Depth 8
$utf8NoBom = [System.Text.UTF8Encoding]::new($false)
[System.IO.File]::WriteAllText($hardwareStatusPath, $hardwareStatusJson + [Environment]::NewLine, $utf8NoBom)

function Test-LocalPort {
    param([int]$Port)
    $client = [System.Net.Sockets.TcpClient]::new()
    try {
        $task = $client.ConnectAsync('127.0.0.1', $Port)
        return $task.Wait(250) -and $client.Connected
    }
    catch {
        return $false
    }
    finally {
        $client.Dispose()
    }
}

function Get-AppProcess {
    param([int]$ProcessId)
    $process = Get-Process -Id $ProcessId -ErrorAction SilentlyContinue
    if (-not $process) {
        return $null
    }
    try {
        $path = $process.Path
        if ($path -and $path.StartsWith($root, [System.StringComparison]::OrdinalIgnoreCase)) {
            return $process
        }
    }
    catch {
        return $null
    }
    return $null
}

function Open-BrowserTabs {
    param([string[]]$Urls)
    $edgeCandidates = @(@(
            (Join-Path ${env:ProgramFiles(x86)} 'Microsoft\Edge\Application\msedge.exe'),
            (Join-Path $env:ProgramFiles 'Microsoft\Edge\Application\msedge.exe'),
            (Join-Path $env:LOCALAPPDATA 'Microsoft\Edge\Application\msedge.exe')
        ) | Where-Object { $_ -and (Test-Path -LiteralPath $_) })

    if ($edgeCandidates.Count -gt 0) {
        try {
            Start-Process -FilePath $edgeCandidates[0] -ArgumentList $Urls
            return
        }
        catch {
            Write-Warning "Could not launch Edge: $($_.Exception.Message)"
        }
    }

    Write-Warning 'Opening with the default browser.'
    foreach ($browserUrl in $Urls) {
        Start-Process -FilePath $browserUrl
    }
}

$mineruUrl = $null
if (Test-Path -LiteralPath $pidFile) {
    $trackedId = 0
    [void][int]::TryParse((Get-Content -LiteralPath $pidFile -Raw).Trim(), [ref]$trackedId)
    $tracked = if ($trackedId -gt 0) { Get-AppProcess -ProcessId $trackedId } else { $null }
    if ($tracked) {
        $trackedUrl = if (Test-Path -LiteralPath $urlFile) {
            (Get-Content -LiteralPath $urlFile -Raw).Trim()
        }
        else {
            'http://127.0.0.1:7860'
        }

        for ($attempt = 0; $attempt -lt 15; $attempt++) {
            try {
                Invoke-WebRequest -Uri $trackedUrl -UseBasicParsing -TimeoutSec 2 | Out-Null
                Write-Host "MinerU is already running: $trackedUrl"
                $mineruUrl = $trackedUrl
                break
            }
            catch {
                Start-Sleep -Seconds 1
            }
        }
    }

    if (-not $mineruUrl) {
        Remove-Item -LiteralPath $pidFile -Force
    }
}

if (-not $mineruUrl) {
    $port = $null
    for ($candidate = 7860; $candidate -le 7870; $candidate++) {
        if (-not (Test-LocalPort -Port $candidate)) {
            $port = $candidate
            break
        }
    }
    if (-not $port) {
        throw 'No free local port was found in the range 7860-7870.'
    }

    $mineruUrl = "http://127.0.0.1:$port"
    $arguments = @(
        'webui',
        '--server-name', '127.0.0.1',
        '--server-port', "$port",
        '--output-dir', 'output',
        '--max-pages', '1000',
        '--api-server-tier', 'standard'
    )

    Write-Host 'Starting MinerU in fully offline mode...'
    Write-Host "Models: $modelDir"
    Write-Host "Output: $outputDir"

    $process = Start-Process `
        -FilePath $mineruKit `
        -ArgumentList $arguments `
        -WorkingDirectory $root `
        -WindowStyle Hidden `
        -RedirectStandardOutput $stdoutLog `
        -RedirectStandardError $stderrLog `
        -PassThru

    Set-Content -LiteralPath $pidFile -Value $process.Id -Encoding ascii
    Set-Content -LiteralPath $urlFile -Value $mineruUrl -Encoding ascii

    $ready = $false
    for ($attempt = 0; $attempt -lt 90; $attempt++) {
        if ($process.HasExited) {
            break
        }
        if (Test-LocalPort -Port $port) {
            try {
                Invoke-WebRequest -Uri $mineruUrl -UseBasicParsing -TimeoutSec 3 | Out-Null
                $ready = $true
                break
            }
            catch {
                # Gradio may accept TCP before the HTTP application is ready.
            }
        }
        Start-Sleep -Seconds 2
        $process.Refresh()
    }

    if (-not $ready) {
        Write-Host ''
        Write-Host "MinerU did not become ready. See: $stderrLog" -ForegroundColor Red
        if (Test-Path -LiteralPath $stderrLog) {
            Get-Content -LiteralPath $stderrLog -Tail 30 -Encoding UTF8
        }
        exit 1
    }
}

$taskCenterUrl = $null
if (Test-Path -LiteralPath $taskCenterPidFile) {
    $trackedTaskCenterId = 0
    [void][int]::TryParse((Get-Content -LiteralPath $taskCenterPidFile -Raw).Trim(), [ref]$trackedTaskCenterId)
    $trackedTaskCenter = if ($trackedTaskCenterId -gt 0) {
        Get-AppProcess -ProcessId $trackedTaskCenterId
    }
    else {
        $null
    }
    if ($trackedTaskCenter -and (Test-Path -LiteralPath $taskCenterUrlFile)) {
        $candidateUrl = (Get-Content -LiteralPath $taskCenterUrlFile -Raw).Trim()
        try {
            Invoke-WebRequest -Uri "$candidateUrl/api/health" -UseBasicParsing -TimeoutSec 2 | Out-Null
            $taskCenterUrl = $candidateUrl
        }
        catch {
            $taskCenterUrl = $null
        }
    }
    if (-not $taskCenterUrl) {
        Remove-Item -LiteralPath $taskCenterPidFile -Force
    }
}

if (-not $taskCenterUrl) {
    $taskCenterPort = $null
    for ($candidate = 7871; $candidate -le 7880; $candidate++) {
        if (-not (Test-LocalPort -Port $candidate)) {
            $taskCenterPort = $candidate
            break
        }
    }
    if (-not $taskCenterPort) {
        throw 'No free task center port was found in the range 7871-7880.'
    }

    $taskCenterUrl = "http://127.0.0.1:$taskCenterPort"
    $env:TASK_CENTER_PORT = "$taskCenterPort"
    $taskCenterProcess = Start-Process `
        -FilePath $python `
        -ArgumentList @('task-center\app.py', '--host', '127.0.0.1', '--port', "$taskCenterPort") `
        -WorkingDirectory $root `
        -WindowStyle Hidden `
        -RedirectStandardOutput $taskCenterOutLog `
        -RedirectStandardError $taskCenterErrLog `
        -PassThru
    Remove-Item Env:TASK_CENTER_PORT -ErrorAction SilentlyContinue

    Set-Content -LiteralPath $taskCenterPidFile -Value $taskCenterProcess.Id -Encoding ascii
    Set-Content -LiteralPath $taskCenterUrlFile -Value $taskCenterUrl -Encoding ascii

    $taskCenterReady = $false
    for ($attempt = 0; $attempt -lt 60; $attempt++) {
        if ($taskCenterProcess.HasExited) {
            break
        }
        try {
            Invoke-WebRequest -Uri "$taskCenterUrl/api/health" -UseBasicParsing -TimeoutSec 2 | Out-Null
            $taskCenterReady = $true
            break
        }
        catch {
            Start-Sleep -Milliseconds 500
        }
        $taskCenterProcess.Refresh()
    }

    if (-not $taskCenterReady) {
        Write-Host "Task center did not become ready. See: $taskCenterErrLog" -ForegroundColor Red
        if (Test-Path -LiteralPath $taskCenterErrLog) {
            Get-Content -LiteralPath $taskCenterErrLog -Tail 30 -Encoding UTF8
        }
        exit 1
    }
}

Open-BrowserTabs -Urls @("$taskCenterUrl/?v=20261218-amd", $mineruUrl)
Write-Host ''
Write-Host "Task center is ready: $taskCenterUrl"
Write-Host "MinerU is ready: $mineruUrl"
Write-Host 'The UI is bound to 127.0.0.1 only. Press Ctrl+C here does not stop the service; use the stop shortcut.'
