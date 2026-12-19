param(
    [Parameter(Mandatory = $true)]
    [string[]]$Files,
    [string]$SignerName = "Everosvky"
)

$ErrorActionPreference = "Stop"

# Busca un certificado de firma de código existente para $SignerName o crea uno nuevo en CurrentUser\My.
$subject = "CN=$SignerName, O=$SignerName"
$cert = Get-ChildItem Cert:\CurrentUser\My -CodeSigningCert |
    Where-Object { $_.Subject -like "*CN=$SignerName*" -and $_.NotAfter -gt (Get-Date).AddDays(30) } |
    Sort-Object NotAfter -Descending |
    Select-Object -First 1

if (-not $cert) {
    Write-Host "Creando certificado de firma de código autofirmado para '$SignerName'..."
    $cert = New-SelfSignedCertificate `
        -Type CodeSigningCert `
        -Subject $subject `
        -FriendlyName "Firma de código - $SignerName" `
        -KeyAlgorithm RSA `
        -KeyLength 2048 `
        -HashAlgorithm SHA256 `
        -NotAfter (Get-Date).AddYears(5) `
        -CertStoreLocation "Cert:\CurrentUser\My"
}

# Exporta únicamente la clave pública (.cer) para consulta o confianza opcional.
$signingDir = Join-Path $PSScriptRoot "signing"
New-Item -ItemType Directory -Path $signingDir -Force | Out-Null
$cerPath = Join-Path $signingDir "${SignerName}.cer"
Export-Certificate -Cert $cert -FilePath $cerPath -Force | Out-Null
Write-Host "Certificado público exportado en: $cerPath"
Write-Host "Huella (Thumbprint): $($cert.Thumbprint)"

foreach ($file in $Files) {
    if (-not (Test-Path $file)) {
        throw "No se encontró el archivo para firmar: $file"
    }
    Write-Host "Firmando: $file"
    try {
        $sig = Set-AuthenticodeSignature -FilePath $file -Certificate $cert -HashAlgorithm SHA256 -TimestampServer "http://timestamp.digicert.com"
    } catch {
        Write-Warning "No se pudo conectar al servidor de sellado de tiempo; firmando sin timestamp."
        $sig = Set-AuthenticodeSignature -FilePath $file -Certificate $cert -HashAlgorithm SHA256
    }
    # Si el timestamp falló devolviendo UnknownError/hash error sin lanzar excepción, reintentar sin timestamp.
    if (-not $sig.SignerCertificate) {
        $sig = Set-AuthenticodeSignature -FilePath $file -Certificate $cert -HashAlgorithm SHA256
    }
    Write-Host "  Firmante: $($sig.SignerCertificate.Subject)"
    Write-Host "  Estado:   $($sig.Status) ($($sig.StatusMessage))"
}
