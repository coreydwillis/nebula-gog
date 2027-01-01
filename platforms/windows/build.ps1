# Builds self-contained .NET 10 Fluent WPF Nebula.exe, bundles the pinned Python 3.12 embeddable runtime
# + nebula_app core, and compiles the single-file Fluent Setup installer:
#   platforms/windows/out/Nebula_<version>_Windows_Setup.exe + .sha256
param([switch]$StageOnly, [switch]$PackageOnly)
$ErrorActionPreference = "Stop"
if ($StageOnly -and $PackageOnly) { throw "Choose StageOnly or PackageOnly, not both." }
Set-Location $PSScriptRoot

$repoRoot = (Resolve-Path "..\..").Path
$product = Get-Content "..\shared\product.json" -Raw | ConvertFrom-Json
$version = [string]$product.version
$asmVer = ($version -split '-')[0]
if ($asmVer -notmatch '^\d+\.\d+\.\d+(\.\d+)?$') { $asmVer = "0.4.0.0" }
elseif (($asmVer -split '\.').Count -eq 3) { $asmVer = "$asmVer.0" }

$pyVer = "3.12.10"
$pyUrl = "https://www.python.org/ftp/python/$pyVer/python-$pyVer-embed-amd64.zip"
$pySha256 = "4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3"

$outDir = Join-Path $PSScriptRoot "out"
$objDir = Join-Path $outDir "obj"
$stageDir = Join-Path $objDir "Nebula"
$cacheDir = Join-Path $env:TEMP "nebula-build-cache"
if (-not $PackageOnly -and (Test-Path $outDir)) {
    if ((Resolve-Path -LiteralPath $outDir).Path -ne (Join-Path $PSScriptRoot "out")) { throw "Unexpected output path" }
    Remove-Item -LiteralPath $outDir -Recurse -Force
}
New-Item -ItemType Directory -Force -Path $objDir, $stageDir, $cacheDir | Out-Null

function Invoke-Checked([string]$what, [scriptblock]$cmd) {
    & $cmd
    if ($LASTEXITCODE -ne 0) { throw "$what failed (exit $LASTEXITCODE)" }
}

if (-not $PackageOnly) {
Write-Host "== Publishing self-contained .NET 10 Fluent WPF Nebula ($version)"
Invoke-Checked "dotnet publish" {
    dotnet publish Nebula.csproj -c Release -r win-x64 --self-contained true -p:PublishSingleFile=false -p:DebugType=None -p:DebugSymbols=false -o $stageDir
}

# Copy shared Python core and metadata
Copy-Item -Recurse "..\..\nebula_app" "$stageDir\core\nebula_app"
Get-ChildItem "$stageDir\core\nebula_app" -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force
Copy-Item -Recurse "..\shared" "$stageDir\shared"
Copy-Item (Join-Path $repoRoot "LICENSE") $stageDir
Copy-Item (Join-Path $repoRoot "README.md") $stageDir
Copy-Item (Join-Path $repoRoot "CREDITS.md") $stageDir

# Download, verify, and bundle official Python embeddable runtime so Windows users need zero prerequisites
$pyZip = Join-Path $cacheDir "python-$pyVer-embed-amd64.zip"
$needDownload = $true
if (Test-Path $pyZip) {
    $existingHash = (Get-FileHash $pyZip -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($existingHash -eq $pySha256) { $needDownload = $false }
}
if ($needDownload) {
    Write-Host "== Downloading Python $pyVer embeddable runtime (win-x64)"
    Invoke-WebRequest -Uri $pyUrl -OutFile $pyZip
    $actualHash = (Get-FileHash $pyZip -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($actualHash -ne $pySha256) {
        Remove-Item -Force $pyZip -ErrorAction SilentlyContinue
        throw "Python embeddable zip SHA-256 mismatch: expected $pySha256, got $actualHash"
    }
}
$pyOut = Join-Path $stageDir "python"
New-Item -ItemType Directory -Force -Path $pyOut | Out-Null
Add-Type -AssemblyName System.IO.Compression.FileSystem
[System.IO.Compression.ZipFile]::ExtractToDirectory($pyZip, $pyOut)
# Remove ._pth so standard PYTHONPATH resolution works identically to system Python
Get-ChildItem $pyOut -Filter "*._pth" | Remove-Item -Force
}
if ($StageOnly) { return }
if (-not (Test-Path -LiteralPath (Join-Path $stageDir "Nebula.exe"))) { throw "Staged Nebula.exe is missing" }

# Locate C# compiler (.NET Framework 4) for zero-prerequisite Fluent Setup executable
$vswhere = "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe"
$csc = $null
if (Test-Path $vswhere) {
    $vsPath = & $vswhere -latest -products * -property installationPath
    if ($vsPath) {
        $cand = Join-Path $vsPath "MSBuild\Current\Bin\Roslyn\csc.exe"
        if (Test-Path $cand) { $csc = $cand }
    }
}
if (-not $csc) {
    $fwCsc = "C:\Windows\Microsoft.NET\Framework\v4.0.30319\csc.exe"
    if (Test-Path $fwCsc) { $csc = $fwCsc }
}
if (-not $csc) { throw "C# compiler (csc.exe) not found." }

$fw = "C:\Windows\Microsoft.NET\Framework\v4.0.30319"
$refs = @(
    "System.dll", "System.Core.dll", "System.Drawing.dll", "System.Windows.Forms.dll",
    "Microsoft.CSharp.dll", "System.IO.Compression.dll", "System.IO.Compression.FileSystem.dll"
) | ForEach-Object { "/reference:$fw\$_" }

$cscBase = @(
    "/nologo", "/target:winexe", "/optimize+", "/warnaserror+", "/platform:anycpu",
    "/win32manifest:$PSScriptRoot\setup\app.manifest", "/win32icon:$PSScriptRoot\Nebula.ico", "/utf8output"
) + $refs
if ($csc -like "*Roslyn*") { $cscBase += "/langversion:7.3" }

$verCs = Join-Path $objDir "VersionInfo.generated.cs"
@"
using System.Reflection;

[assembly: AssemblyCompany("Corey Willis")]
[assembly: AssemblyProduct("Nebula")]
[assembly: AssemblyVersion("$asmVer")]
[assembly: AssemblyFileVersion("$asmVer")]
[assembly: AssemblyInformationalVersion("$version")]

namespace NebulaSetup
{
    static partial class ProductInfo
    {
        public const string Version = "$version";
    }
}
"@ | Set-Content -LiteralPath $verCs -Encoding UTF8

Write-Host "== Packing embedded installer payload"
$payloadZip = Join-Path $objDir "payload.zip"
[System.IO.Compression.ZipFile]::CreateFromDirectory($stageDir, $payloadZip, [System.IO.Compression.CompressionLevel]::Optimal, $false)

$commonSrc = Get-ChildItem "$PSScriptRoot\setup_common\*.cs" | ForEach-Object { $_.FullName }
$setupSrc = Get-ChildItem "$PSScriptRoot\setup\*.cs" | ForEach-Object { $_.FullName }

$setupName = "Nebula_${version}_Windows_Setup.exe"
$setupExe = Join-Path $outDir $setupName
Write-Host "== Building $setupName"
Invoke-Checked $setupName {
    & $csc @cscBase "/out:$setupExe" "/resource:$payloadZip,payload.zip" $verCs @commonSrc @setupSrc
}

$hash = (Get-FileHash $setupExe -Algorithm SHA256).Hash.ToLowerInvariant()
"$hash *$setupName" | Set-Content -LiteralPath "$setupExe.sha256" -Encoding ASCII
Write-Host ("== Done: {0} ({1:N2} MB) SHA256 {2}" -f $setupExe, ((Get-Item $setupExe).Length / 1MB), $hash)
Get-Item "$outDir\*_Setup.exe*"
