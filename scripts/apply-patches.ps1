param(
    [string]$SitePackages = ""
)

$ErrorActionPreference = 'Stop'

$root = Split-Path -Parent $PSScriptRoot
if (-not $SitePackages) {
    $SitePackages = Join-Path $root '.venv\Lib\site-packages'
}
if (-not (Test-Path -LiteralPath $SitePackages)) {
    throw "site-packages directory not found: $SitePackages"
}
$gitCommand = Get-Command git -ErrorAction SilentlyContinue
if (-not $gitCommand) {
    throw 'Git is required to apply upstream patches.'
}

$patchFiles = @(
    (Join-Path $root 'patches\mineru-4.0.12.patch'),
    (Join-Path $root 'patches\docvortex-0.5.16.patch')
)
Push-Location $SitePackages
try {
    foreach ($patch in $patchFiles) {
        if (-not (Test-Path -LiteralPath $patch)) {
            throw "Patch not found: $patch"
        }
        & $gitCommand.Source apply --check --ignore-whitespace $patch 2>$null
        if ($LASTEXITCODE -eq 0) {
            & $gitCommand.Source apply --ignore-whitespace $patch
            if ($LASTEXITCODE -ne 0) {
                throw "Failed to apply patch: $patch"
            }
            Write-Host "Applied $(Split-Path -Leaf $patch)"
            continue
        }

        & $gitCommand.Source apply --reverse --check --ignore-whitespace $patch 2>$null
        if ($LASTEXITCODE -eq 0) {
            Write-Host "Already applied: $(Split-Path -Leaf $patch)"
            continue
        }
        throw "Patch does not match the installed package version: $patch"
    }
}
finally {
    Pop-Location
}

Write-Host 'All upstream patches are present.'
