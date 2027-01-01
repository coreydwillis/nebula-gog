param(
    [Parameter(Mandatory=$true)][string[]]$Paths,
    [Parameter(Mandatory=$true)][string]$ExpectedPublisher
)
$ErrorActionPreference = "Stop"
foreach ($assetPath in $Paths) {
    if (-not (Test-Path -LiteralPath $assetPath -PathType Leaf)) { throw "Signed file is missing" }
    $signature = Get-AuthenticodeSignature -LiteralPath $assetPath
    if ($signature.Status -ne 'Valid' -or -not $signature.SignerCertificate -or -not $signature.TimeStamperCertificate) {
        throw "A valid, timestamped Authenticode signature is required: $assetPath"
    }
    $publisher = $signature.SignerCertificate.GetNameInfo([System.Security.Cryptography.X509Certificates.X509NameType]::SimpleName, $false)
    if ($publisher -cne $ExpectedPublisher) { throw "Unexpected signing publisher: $assetPath" }
}
