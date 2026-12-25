param(
    [ValidateSet('auto', 'nvidia-cuda', 'amd-windows')]
    [string]$Hardware = 'auto',
    [switch]$SkipModels,
    [string]$ModelSource = 'modelscope',
    [string]$TorchIndexUrl = ''
)

$ErrorActionPreference = 'Stop'

$root = Split-Path -Parent $PSScriptRoot
. (Join-Path $PSScriptRoot 'hardware-profile.ps1')

$runtimeRoot = Join-Path $root 'runtime\python'
$mineruHome = Join-Path $root 'data\mineru-home'
$configPath = Join-Path $mineruHome 'config.yaml'
$modelDir = Join-Path $mineruHome 'models'
$utf8NoBom = [System.Text.UTF8Encoding]::new($false)

function Test-ProjectServiceRunning {
    foreach ($name in @('mineru.pid', 'task-center.pid')) {
        $pidPath = Join-Path $root "run\$name"
        if (-not (Test-Path -LiteralPath $pidPath)) {
            continue
        }
        $trackedId = 0
        [void][int]::TryParse((Get-Content -LiteralPath $pidPath -Raw -ErrorAction SilentlyContinue).Trim(), [ref]$trackedId)
        if ($trackedId -le 0) {
            continue
        }
        $process = Get-Process -Id $trackedId -ErrorAction SilentlyContinue
        if ($process) {
            try {
                if ($process.Path -and $process.Path.StartsWith($root, [System.StringComparison]::OrdinalIgnoreCase)) {
                    throw 'MinerU or the task center is currently running. Run 停止 MinerU.cmd (or .\scripts\stop.ps1) before changing hardware profiles.'
                }
            }
            catch [System.UnauthorizedAccessException] {
                # Cannot verify process ownership; leave it untouched.
            }
        }
    }
}

function Remove-ProjectDirectory {
    param([Parameter(Mandatory = $true)][string]$Path)
    if (-not (Test-Path -LiteralPath $Path)) {
        return
    }
    $resolvedRoot = (Resolve-Path -LiteralPath $root).Path
    $resolvedPath = (Resolve-Path -LiteralPath $Path).Path
    if (-not $resolvedPath.StartsWith($resolvedRoot + '\', [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "Refusing to remove a directory outside the project: $resolvedPath"
    }
    Remove-Item -LiteralPath $resolvedPath -Recurse -Force
}

foreach ($directory in @($runtimeRoot, $mineruHome, $modelDir, (Join-Path $root 'data\temp'), (Join-Path $root 'data\cache'))) {
    New-Item -ItemType Directory -Force -Path $directory | Out-Null
}

Test-ProjectServiceRunning

$uvCommand = Get-Command uv -ErrorAction SilentlyContinue
$uv = if ($uvCommand) { $uvCommand.Source } else { $null }
if (-not $uv) {
    $localUv = Join-Path $root 'bootstrap\uv.exe'
    if (Test-Path -LiteralPath $localUv) {
        $uv = $localUv
    }
}
if (-not $uv) {
    throw 'uv was not found. Install uv 0.13.4 or place uv.exe under bootstrap\uv.exe.'
}

$env:UV_CACHE_DIR = Join-Path $root 'data\cache\uv'
$env:UV_PYTHON_INSTALL_DIR = $runtimeRoot

$runtimePythonCandidates = Get-ChildItem -LiteralPath $runtimeRoot -Directory -Filter 'cpython-3.12*-windows-x86_64-none' -ErrorAction SilentlyContinue |
    Where-Object { Test-Path -LiteralPath (Join-Path $_.FullName 'python.exe') } |
    Sort-Object {
        $versionText = $_.Name -replace '^cpython-', '' -replace '-windows-x86_64-none$', ''
        try { [version]$versionText } catch { [version]'0.0.0' }
    } -Descending
$runtimePython = $runtimePythonCandidates | Select-Object -First 1
if (-not $runtimePython) {
    & $uv python install 3.12.15 --no-registry
    if ($LASTEXITCODE -ne 0) {
        throw 'Failed to install project-local Python 3.12.15.'
    }
    $runtimePythonCandidates = Get-ChildItem -LiteralPath $runtimeRoot -Directory -Filter 'cpython-3.12*-windows-x86_64-none' |
        Where-Object { Test-Path -LiteralPath (Join-Path $_.FullName 'python.exe') } |
        Sort-Object {
            $versionText = $_.Name -replace '^cpython-', '' -replace '-windows-x86_64-none$', ''
            try { [version]$versionText } catch { [version]'0.0.0' }
        } -Descending
    $runtimePython = $runtimePythonCandidates | Select-Object -First 1
}
if (-not $runtimePython) {
    throw "Python runtime installation was not found under: $runtimeRoot"
}
$runtimePythonExe = Join-Path $runtimePython.FullName 'python.exe'

$profileId = Resolve-ProjectHardwareProfileId -Root $root -Requested $Hardware -PythonPath $runtimePythonExe
$profile = Import-ProjectHardwareProfile -Root $root -ProfileId $profileId
$gpus = @(Get-ActiveGpuInfo -Root $root -PythonPath $runtimePythonExe)
$matchingGpus = @(Assert-ProfileMatchesDetectedHardware -Profile $profile -Gpus $gpus)

$requirementsPath = Join-Path $root $profile.requirements
if (-not (Test-Path -LiteralPath $requirementsPath)) {
    throw "Dependency lock file not found: $requirementsPath"
}

if ($profileId -eq 'amd-windows') {
    try {
        $probeOutput = & $runtimePythonExe -X utf8 (Join-Path $PSScriptRoot 'hardware_probe.py') --require-vendor amd --json
        if ($LASTEXITCODE -ne 0) {
            throw 'AMD Vulkan device enumeration failed.'
        }
    }
    catch {
        throw "AMD profile requires a working Vulkan driver and an AMD GPU. Check the AMD Adrenalin driver. Details: $($_.Exception.Message)"
    }
}

$candidateName = ".venv.next-$([guid]::NewGuid().ToString('N').Substring(0, 8))"
$candidateVenv = Join-Path $root $candidateName
$candidateConfig = Join-Path $mineruHome "config.$candidateName.yaml"
$swapped = $false
$backupVenv = Join-Path $root ".venv.previous-$([guid]::NewGuid().ToString('N').Substring(0, 8))"

try {
    & $uv venv --python $runtimePythonExe $candidateVenv
    if ($LASTEXITCODE -ne 0) {
        throw 'Failed to create temporary virtual environment.'
    }

    $candidatePython = Join-Path $candidateVenv 'Scripts\python.exe'
    $candidateVenvConfig = Join-Path $candidateVenv 'pyvenv.cfg'
    $expectedHome = "home = $($runtimePython.FullName)"
    $updatedLines = foreach ($line in (Get-Content -LiteralPath $candidateVenvConfig -Encoding UTF8)) {
        if ($line -match '^home\s*=') { $expectedHome } else { $line }
    }
    [System.IO.File]::WriteAllLines($candidateVenvConfig, $updatedLines, $utf8NoBom)

    if ($profileId -eq 'amd-windows') {
        # The AMD lock is a complete transitive freeze and provides onnxruntime
        # through onnxruntime-directml. --no-deps prevents MinerU metadata from
        # pulling a conflicting CPU/CUDA onnxruntime distribution.
        & $uv pip install --python $candidatePython --no-deps -r $requirementsPath
    }
    else {
        $resolvedTorchIndex = if ($TorchIndexUrl) { $TorchIndexUrl } else { [string]$profile.torch_index_url }
        & $uv pip install --python $candidatePython -r $requirementsPath --extra-index-url $resolvedTorchIndex
    }
    if ($LASTEXITCODE -ne 0) {
        throw "Dependency installation failed for hardware profile '$profileId'."
    }

    $candidateSitePackages = Join-Path $candidateVenv 'Lib\site-packages'
    & (Join-Path $PSScriptRoot 'apply-patches.ps1') -SitePackages $candidateSitePackages
    if ($LASTEXITCODE -ne 0) {
        throw 'Upstream patch application failed.'
    }

    & $candidatePython -X utf8 (Join-Path $PSScriptRoot 'verify_runtime.py') --profile $profileId | Out-Host
    if ($LASTEXITCODE -ne 0) {
        throw "Runtime verification failed for hardware profile '$profileId'."
    }

    $mineruHomeForYaml = $mineruHome.Replace('\', '/')
    $configText = @"
model:
  source: local
  base_dir: '$mineruHomeForYaml/models'
  small_backend: $($profile.small_backend)
  vlm:
    engine: $($profile.vlm_engine)
"@
    [System.IO.File]::WriteAllText($candidateConfig, $configText + [Environment]::NewLine, $utf8NoBom)

    Set-ProjectHardwareEnvironment -Profile $profile -MineruHome $mineruHome -ConfigPath $candidateConfig -TempDir (Join-Path $root 'data\temp') -Root $root

    $mineruKit = Join-Path $candidateVenv 'Scripts\mineru-kit.exe'
    if (-not $SkipModels) {
        & $mineruKit models download --tier standard --small-backend $profile.small_backend --vlm-engine $profile.vlm_engine --source $ModelSource
        if ($LASTEXITCODE -ne 0) {
            throw 'Model download failed.'
        }
    }

    & $mineruKit models verify --tier standard --small-backend $profile.small_backend --vlm-engine $profile.vlm_engine
    if ($LASTEXITCODE -ne 0) {
        throw 'Local Standard models are incomplete.'
    }

    $finalVenv = Join-Path $root '.venv'
    if (Test-Path -LiteralPath $finalVenv) {
        Move-Item -LiteralPath $finalVenv -Destination $backupVenv
    }
    try {
        Move-Item -LiteralPath $candidateVenv -Destination $finalVenv
        $swapped = $true
    }
    catch {
        if ((Test-Path -LiteralPath $backupVenv) -and -not (Test-Path -LiteralPath $finalVenv)) {
            Move-Item -LiteralPath $backupVenv -Destination $finalVenv
        }
        throw
    }

    # uv console-script launchers on Windows embed the environment path at
    # install time. Recreate MinerU's launchers in the final .venv, then reapply
    # the MinerU patch because the reinstall restores the clean package files.
    $finalPython = Join-Path $finalVenv 'Scripts\python.exe'
    $mineruRequirement = (Get-Content -LiteralPath $requirementsPath -Encoding UTF8 |
        Where-Object { $_ -match '^mineru==' } |
        Select-Object -First 1).Trim()
    & $uv pip install --python $finalPython --no-deps --reinstall $mineruRequirement
    if ($LASTEXITCODE -ne 0) {
        throw 'Failed to recreate final-workspace launchers.'
    }
    & (Join-Path $PSScriptRoot 'apply-patches.ps1') -SitePackages (Join-Path $finalVenv 'Lib\site-packages')
    if ($LASTEXITCODE -ne 0) {
        throw 'Failed to reapply upstream patches after launcher repair.'
    }
    & $finalPython -X utf8 (Join-Path $PSScriptRoot 'verify_runtime.py') --profile $profileId | Out-Host
    if ($LASTEXITCODE -ne 0) {
        throw "Final runtime verification failed for hardware profile '$profileId'."
    }
    $finalMineruKit = Join-Path $finalVenv 'Scripts\mineru-kit.exe'
    & $finalMineruKit models verify --tier standard --small-backend $profile.small_backend --vlm-engine $profile.vlm_engine
    if ($LASTEXITCODE -ne 0) {
        throw 'Final local model verification failed.'
    }

    if (Test-Path -LiteralPath $configPath) {
        [System.IO.File]::Copy($candidateConfig, $configPath, $true)
    }
    else {
        Move-Item -LiteralPath $candidateConfig -Destination $configPath
    }

    $activeProfile = [ordered]@{
        id = $profileId
        display_name = [string]$profile.display_name
        vendor = [string]$profile.vendor
        requirements = [string]$profile.requirements
        small_backend = [string]$profile.small_backend
        vlm_engine = [string]$profile.vlm_engine
        gpus = @($matchingGpus | ForEach-Object { $_.Name })
        installed_at = (Get-Date).ToString('o')
    }
    $activePath = Join-Path $root 'data\hardware-profile.json'
    [System.IO.File]::WriteAllText($activePath, ($activeProfile | ConvertTo-Json -Depth 5) + [Environment]::NewLine, $utf8NoBom)

    if (Test-Path -LiteralPath $backupVenv) {
        Remove-ProjectDirectory -Path $backupVenv
    }
}
catch {
    if ($swapped) {
        $activeVenv = Join-Path $root '.venv'
        if (Test-Path -LiteralPath $backupVenv) {
            if (Test-Path -LiteralPath $activeVenv) {
                Remove-ProjectDirectory -Path $activeVenv
            }
            Move-Item -LiteralPath $backupVenv -Destination $activeVenv
            Write-Warning 'Hardware profile activation failed; the previous .venv was restored.'
        }
        elseif (Test-Path -LiteralPath $activeVenv) {
            Remove-ProjectDirectory -Path $activeVenv
        }
        $swapped = $false
    }
    throw
}
finally {
    if (-not $swapped -and (Test-Path -LiteralPath $candidateVenv)) {
        Remove-ProjectDirectory -Path $candidateVenv
    }
    if (Test-Path -LiteralPath $candidateConfig) {
        Remove-Item -LiteralPath $candidateConfig -Force -ErrorAction SilentlyContinue
    }
}

Write-Host ''
Write-Host "Installed hardware profile: $profileId ($($profile.display_name))"
Write-Host "Models: $modelDir"
Write-Host 'Start with: .\scripts\start.ps1'
