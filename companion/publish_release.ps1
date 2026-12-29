$ErrorActionPreference='Stop'
$bundle=Split-Path -Parent $PSScriptRoot
$project=$bundle
$cursor=Get-Item -LiteralPath $bundle
while ($cursor.Parent) {
    $cursor=$cursor.Parent
    if ((Test-Path -LiteralPath (Join-Path $cursor.FullName 'AGENTS.md')) -and (Test-Path -LiteralPath (Join-Path $cursor.FullName 'Upload'))) { $project=$cursor.FullName; break }
}
$python=Join-Path $project 'Testing Tool\auto_korean_runtime\venv\Scripts\python.exe'
$env:PYTHONUTF8='1'
$env:PYTHONDONTWRITEBYTECODE='1'
& $python (Join-Path $PSScriptRoot 'build_release.py')
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Host ('업로드 파일: '+(Join-Path $bundle 'publish\dst_auto_korean.zip'))
Write-Host ('업로드 파일: '+(Join-Path $bundle 'publish\update.json'))
