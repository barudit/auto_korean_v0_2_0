$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$bundle = Split-Path -Parent $PSScriptRoot
$project = $bundle
$cursor = Get-Item -LiteralPath $bundle
while ($cursor.Parent) {
    $cursor = $cursor.Parent
    if ((Test-Path -LiteralPath (Join-Path $cursor.FullName 'AGENTS.md')) -and (Test-Path -LiteralPath (Join-Path $cursor.FullName 'Upload'))) { $project = $cursor.FullName; break }
}
$python = Join-Path $project 'Testing Tool\auto_korean_runtime\venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { Write-Host 'Run setup.bat first.'; exit 1 }
$env:PYTHONUTF8 = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
& $python 'bridge.py' @args
exit $LASTEXITCODE
