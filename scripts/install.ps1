param(
    [switch]$SkipModels,
    [string]$ModelSource = 'modelscope',
    [string]$TorchIndexUrl = 'https://download.pytorch.org/whl/cu128'
)

$ErrorActionPreference = 'Stop'

$root = Split-Path -Parent $PSScriptRoot
$requirements = Join-Path $root 'requirements.lock.txt'
$venvPython = Join-Path $root '.venv\Scripts\python.exe'
$runtimeRoot = Join-Path $root 'runtime\python'
$mineruHome = Join-Path $root 'data\mineru-home'
$configPath = Join-Path $mineruHome 'config.yaml'
$modelDir = Join-Path $mineruHome 'models'
$venvConfig = Join-Path $root '.venv\pyvenv.cfg'

foreach ($directory in @($runtimeRoot, $mineruHome, $modelDir, (Join-Path $root 'data\temp'))) {
    New-Item -ItemType Directory -Force -Path $directory | Out-Null
}
if (-not (Test-Path -LiteralPath $requirements)) {
    throw "Dependency lock file not found: $requirements"
}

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

if (-not (Test-Path -LiteralPath $venvPython)) {
    & $uv venv --python (Join-Path $runtimePython.FullName 'python.exe') (Join-Path $root '.venv')
    if ($LASTEXITCODE -ne 0) {
        throw 'Failed to create .venv.'
    }
}

$runtimeHome = $runtimePython.FullName
$venvLines = Get-Content -LiteralPath $venvConfig -Encoding UTF8
$updatedLines = foreach ($line in $venvLines) {
    if ($line -match '^home\s*=') { "home = $runtimeHome" } else { $line }
}
$utf8NoBom = [System.Text.UTF8Encoding]::new($false)
[System.IO.File]::WriteAllLines($venvConfig, $updatedLines, $utf8NoBom)

& $uv pip install --python $venvPython -r $requirements --extra-index-url $TorchIndexUrl
if ($LASTEXITCODE -ne 0) {
    throw 'Dependency installation failed.'
}

& (Join-Path $PSScriptRoot 'apply-patches.ps1')
if ($LASTEXITCODE -ne 0) {
    throw 'Upstream patch application failed.'
}

$mineruHomeForYaml = $mineruHome.Replace('\', '/')
$configText = @"
model:
  source: local
  base_dir: '$mineruHomeForYaml/models'
  small_backend: torch
  vlm:
    engine: lmdeploy
"@
[System.IO.File]::WriteAllText($configPath, $configText + [Environment]::NewLine, $utf8NoBom)

$env:MINERU_HOME = $mineruHome
$env:MINERU_CONFIG = $configPath
$env:MINERU_MODEL_SOURCE = 'local'
$env:MINERU_MODEL_SMALL_BACKEND = 'torch'
$env:MINERU_MODEL_VLM_ENGINE = 'lmdeploy'
$env:MODELSCOPE_CACHE = Join-Path $root 'data\cache\modelscope'
$env:HF_HOME = Join-Path $root 'data\cache\huggingface'
$env:TMPDIR = Join-Path $root 'data\temp'

$mineruKit = Join-Path $root '.venv\Scripts\mineru-kit.exe'
if (-not $SkipModels) {
    & $mineruKit models download --tier standard --small-backend torch --vlm-engine lmdeploy --source $ModelSource
    if ($LASTEXITCODE -ne 0) {
        throw 'Model download failed.'
    }
}

& $mineruKit models verify --tier standard --small-backend torch --vlm-engine lmdeploy
if ($LASTEXITCODE -ne 0) {
    throw 'Local Standard models are incomplete.'
}

Write-Host ''
Write-Host 'Installation complete.'
Write-Host 'Start with: .\scripts\start.ps1'
