$ErrorActionPreference = 'Stop'

$root = Split-Path -Parent $PSScriptRoot
$urlFile = Join-Path $root 'run\task-center.url'
$url = $null

if (Test-Path -LiteralPath $urlFile) {
    $candidate = (Get-Content -LiteralPath $urlFile -Raw).Trim()
    try {
        Invoke-WebRequest -Uri "$candidate/api/health" -UseBasicParsing -TimeoutSec 2 | Out-Null
        $url = $candidate
    }
    catch {
        $url = $null
    }
}

if (-not $url) {
    & (Join-Path $PSScriptRoot 'start.ps1')
    exit $LASTEXITCODE
}

$edgeCandidates = @(@(
        (Join-Path ${env:ProgramFiles(x86)} 'Microsoft\Edge\Application\msedge.exe'),
        (Join-Path $env:ProgramFiles 'Microsoft\Edge\Application\msedge.exe'),
        (Join-Path $env:LOCALAPPDATA 'Microsoft\Edge\Application\msedge.exe')
    ) | Where-Object { $_ -and (Test-Path -LiteralPath $_) })

if ($edgeCandidates.Count -gt 0) {
    Start-Process -FilePath $edgeCandidates[0] -ArgumentList "$url/?v=20261023-restore"
}
else {
    Start-Process -FilePath "$url/?v=20261023-restore"
}
