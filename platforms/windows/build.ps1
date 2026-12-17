# Builds platforms/windows/out/Nebula_<version>_Windows.zip
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$product = Get-Content "..\shared\product.json" -Raw | ConvertFrom-Json
$version = $product.version
$outDir = "out\Nebula"

if (Test-Path "out") { Remove-Item -Recurse -Force "out" }
dotnet publish Nebula.csproj -c Release -r win-x64 --self-contained false -o $outDir

Copy-Item -Recurse "..\..\nebula_app" "$outDir\core\nebula_app"
Copy-Item -Recurse "..\shared" "$outDir\shared"

Compress-Archive -Path "$outDir\*" -DestinationPath "out\Nebula_${version}_Windows.zip" -Force
Get-Item "out\*.zip"
