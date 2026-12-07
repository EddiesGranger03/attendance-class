# Prompts for the production database URL without echoing it, runs the read-only JSON backup,
# then clears the secret from the environment. Usage: & .\backend\scripts\run_backup.ps1
$ErrorActionPreference = "Stop"
$secure = Read-Host "Paste External Database URL from Render (input hidden), then press Enter" -AsSecureString
$bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
try {
    $env:BACKUP_DATABASE_URL = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr)
    if ([string]::IsNullOrWhiteSpace($env:BACKUP_DATABASE_URL)) { throw "Empty URL - backup cancelled." }
    python (Join-Path $PSScriptRoot "backup_db.py")
    if ($LASTEXITCODE -ne 0) { throw "Backup failed (exit $LASTEXITCODE)." }
}
finally {
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
    Remove-Item Env:\BACKUP_DATABASE_URL -ErrorAction SilentlyContinue
}
