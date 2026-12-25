$script:ProjectHardwareProfiles = @('nvidia-cuda', 'amd-windows')
$script:ProjectScriptsDir = $PSScriptRoot

function Get-ProjectHardwareProfilePath {
    param([Parameter(Mandatory = $true)][string]$Root)
    return (Join-Path $Root 'config\hardware')
}

function Import-ProjectHardwareProfile {
    param(
        [Parameter(Mandatory = $true)][string]$Root,
        [Parameter(Mandatory = $true)][ValidateSet('nvidia-cuda', 'amd-windows')][string]$ProfileId
    )
    $path = Join-Path (Get-ProjectHardwareProfilePath -Root $Root) "$ProfileId.json"
    if (-not (Test-Path -LiteralPath $path)) {
        throw "Hardware profile not found: $path"
    }
    $profile = Get-Content -LiteralPath $path -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($profile.id -ne $ProfileId) {
        throw "Hardware profile id mismatch: expected '$ProfileId', found '$($profile.id)'"
    }
    foreach ($property in @('display_name', 'vendor', 'requirements', 'small_backend', 'vlm_engine', 'env')) {
        if ($null -eq $profile.$property) {
            throw "Hardware profile '$ProfileId' is missing '$property'"
        }
    }
    return $profile
}

function Get-DetectedGpuInfo {
    $controllers = Get-CimInstance Win32_VideoController -ErrorAction SilentlyContinue
    if (-not $controllers) {
        return @()
    }
    $result = foreach ($controller in $controllers) {
        $name = [string]$controller.Name
        $compatibility = [string]$controller.AdapterCompatibility
        $pnpId = [string]$controller.PNPDeviceID
        $marker = "$name $compatibility $pnpId"
        $vendor = 'other'
        if ($marker -match 'NVIDIA|VEN_10DE') {
            $vendor = 'nvidia'
        }
        elseif ($marker -match 'AMD|Radeon|Advanced Micro Devices|VEN_1002') {
            $vendor = 'amd'
        }
        [pscustomobject]@{
            Name = $name
            Vendor = $vendor
            DriverVersion = [string]$controller.DriverVersion
            PnpDeviceId = $pnpId
        }
    }
    return @($result)
}

function Get-VulkanGpuInfo {
    param([string]$PythonPath)
    if (-not $PythonPath -or -not (Test-Path -LiteralPath $PythonPath)) {
        return @()
    }
    $probe = Join-Path $script:ProjectScriptsDir 'hardware_probe.py'
    if (-not (Test-Path -LiteralPath $probe)) {
        return @()
    }
    try {
        $startInfo = [System.Diagnostics.ProcessStartInfo]::new()
        $startInfo.FileName = $PythonPath
        $startInfo.Arguments = "-X utf8 `"$probe`" --json"
        $startInfo.UseShellExecute = $false
        $startInfo.CreateNoWindow = $true
        $startInfo.RedirectStandardOutput = $true
        $startInfo.RedirectStandardError = $true
        $process = [System.Diagnostics.Process]::Start($startInfo)
        $stdout = $process.StandardOutput.ReadToEnd()
        $stderr = $process.StandardError.ReadToEnd()
        $process.WaitForExit()
        if (-not $stdout.Trim()) {
            return @()
        }
        $parsed = $stdout | ConvertFrom-Json
    }
    catch {
        return @()
    }
    if (-not $parsed.vulkan_available) {
        return @()
    }
    return @(
        $parsed.devices | ForEach-Object {
            [pscustomobject]@{
                Name = [string]$_.name
                Vendor = [string]$_.vendor
                DriverVersion = ''
                PnpDeviceId = ''
                DeviceType = [string]$_.device_type
            }
        }
    )
}

function Get-ActiveGpuInfo {
    param(
        [Parameter(Mandatory = $true)][string]$Root,
        [string]$PythonPath = ''
    )
    $vulkan = @(Get-VulkanGpuInfo -PythonPath $PythonPath)
    $supported = @($vulkan | Where-Object { $_.Vendor -in @('nvidia', 'amd') })
    if ($supported.Count -gt 0) {
        return $supported
    }
    if ($vulkan.Count -gt 0) {
        # Vulkan answered but only exposes an unsupported/software adapter.
        return $supported
    }
    return @(Get-DetectedGpuInfo)
}

function Resolve-ProjectHardwareProfileId {
    param(
        [Parameter(Mandatory = $true)][string]$Root,
        [string]$Requested = 'auto',
        [string]$PythonPath = ''
    )
    $normalized = $Requested.Trim().ToLowerInvariant()
    if ($normalized -in $script:ProjectHardwareProfiles) {
        [void](Import-ProjectHardwareProfile -Root $Root -ProfileId $normalized)
        return $normalized
    }
    if ($normalized -ne 'auto') {
        throw "Unsupported hardware profile '$Requested'. Use auto, nvidia-cuda or amd-windows."
    }
    $gpus = @(Get-ActiveGpuInfo -Root $Root -PythonPath $PythonPath)
    $vendors = @($gpus | Where-Object { $_.Vendor -in @('nvidia', 'amd') } | Select-Object -ExpandProperty Vendor -Unique)
    if ($vendors.Count -eq 1 -and $vendors[0] -eq 'nvidia') {
        return 'nvidia-cuda'
    }
    if ($vendors.Count -eq 1 -and $vendors[0] -eq 'amd') {
        return 'amd-windows'
    }
    if ($vendors.Count -gt 1) {
        throw "Both NVIDIA and AMD Vulkan devices are active. Run install.ps1 -Hardware nvidia-cuda or -Hardware amd-windows explicitly."
    }
    $names = ($gpus | ForEach-Object { $_.Name }) -join ', '
    if (-not $names) {
        $names = 'none detected'
    }
    throw "Unable to choose a hardware profile. Detected GPUs: $names. Run install.ps1 -Hardware nvidia-cuda or -Hardware amd-windows explicitly."
}

function Get-ActiveProjectHardwareProfileId {
    param([Parameter(Mandatory = $true)][string]$Root)
    $activePath = Join-Path $Root 'data\hardware-profile.json'
    if (Test-Path -LiteralPath $activePath) {
        $active = Get-Content -LiteralPath $activePath -Raw -Encoding UTF8 | ConvertFrom-Json
        $id = [string]$active.id
        if ($id -notin $script:ProjectHardwareProfiles) {
            throw "Invalid active hardware profile '$id' in $activePath"
        }
        return $id
    }
    # Existing installations predate hardware profiles and are NVIDIA CUDA installations.
    $legacyPython = Join-Path $Root '.venv\Scripts\python.exe'
    if (Test-Path -LiteralPath $legacyPython) {
        return 'nvidia-cuda'
    }
    throw 'No installed hardware profile was found. Run .\scripts\install.ps1 first.'
}

function Assert-ProfileMatchesDetectedHardware {
    param(
        [Parameter(Mandatory = $true)]$Profile,
        [Parameter(Mandatory = $true)][AllowEmptyCollection()][array]$Gpus
    )
    $matching = @($Gpus | Where-Object { $_.Vendor -eq $Profile.vendor })
    if ($matching.Count -gt 0) {
        return $matching
    }
    $names = ($Gpus | ForEach-Object { $_.Name }) -join ', '
    if (-not $names) {
        $names = 'none detected'
    }
    throw "Active profile '$($Profile.id)' requires a $($Profile.vendor) GPU, but detected GPUs are: $names. Stop the service and run install.ps1 -Hardware $($Profile.id) for the correct hardware."
}

function Set-ProjectHardwareEnvironment {
    param(
        [Parameter(Mandatory = $true)]$Profile,
        [Parameter(Mandatory = $true)][string]$MineruHome,
        [Parameter(Mandatory = $true)][string]$ConfigPath,
        [Parameter(Mandatory = $true)][string]$TempDir,
        [Parameter(Mandatory = $true)][string]$Root
    )
    $env:MINERU_HOME = $MineruHome
    $env:MINERU_CONFIG = $ConfigPath
    $env:MINERU_MODEL_SOURCE = 'local'
    $env:MODELSCOPE_CACHE = Join-Path $Root 'data\cache\modelscope'
    $env:HF_HOME = Join-Path $Root 'data\cache\huggingface'
    $env:TMPDIR = $TempDir
    foreach ($property in $Profile.env.PSObject.Properties) {
        [Environment]::SetEnvironmentVariable($property.Name, [string]$property.Value, 'Process')
    }
}

