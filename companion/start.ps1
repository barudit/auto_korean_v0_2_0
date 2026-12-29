param([switch]$SkipUpdate)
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
& $python (Join-Path $PSScriptRoot 'control_service.py') stop-background
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
if (-not $SkipUpdate) {
    & $python (Join-Path $PSScriptRoot 'updater.py') --startup
    $updateResult=$LASTEXITCODE
    if ($updateResult -eq 30) { Write-Host '[자동 업데이트] 복구가 필요해 시작을 멈춥니다. BackUP과 업데이트 기록을 확인하세요.'; exit 1 }
    if ($updateResult -eq 21) { Write-Host '[자동 업데이트] 이미 실행 중인 번역창을 Ctrl+G로 종료하고 다시 시작하면 적용됩니다.'; exit 0 }
    if ($updateResult -eq 11) {
        & powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'setup.ps1')
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }
    if ($updateResult -eq 10 -or $updateResult -eq 11) {
        & powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'start.ps1') -SkipUpdate @args
        exit $LASTEXITCODE
    }
}
$preparedVersion=(Get-Content -LiteralPath (Join-Path $bundle 'version.json') -Raw -Encoding UTF8 | ConvertFrom-Json).version
$installedInfo = "D:\Steam\steamapps\common\Don't Starve Together\mods\dst_auto_korean\modinfo.lua"
if (Test-Path -LiteralPath $installedInfo) {
    $installedText=Get-Content -LiteralPath $installedInfo -Raw -Encoding UTF8
    if ($installedText -match 'version\s*=\s*"([0-9.]+)"') {
        Write-Host ("[게임 모드] 설치된 버전: " + $Matches[1] + " / 준비된 버전: " + $preparedVersion)
        if ($Matches[1] -ne $preparedVersion) { Write-Host '[게임 모드] 새 연결 알림과 주기적 재확인은 준비된 게임 모드 폴더로 교체 후 적용됩니다.' }
    }
}
& $python (Join-Path $PSScriptRoot 'ensure_features.py')
& $python 'bridge.py' @args
exit $LASTEXITCODE
