$ErrorActionPreference='Stop'
try {
    $bundle=Split-Path -Parent $PSScriptRoot
    $project=Split-Path -Parent (Split-Path -Parent $bundle)
    $source=Join-Path $bundle 'dst_auto_korean'
    $preparedVersion=(Get-Content -LiteralPath (Join-Path $bundle 'version.json') -Raw -Encoding UTF8 | ConvertFrom-Json).version
    $target="D:\Steam\steamapps\common\Don't Starve Together\mods\dst_auto_korean"
    $info=Join-Path $target 'modinfo.lua'
    if (-not (Test-Path -LiteralPath (Join-Path $project 'AGENTS.md'))) { throw '프로젝트 경로를 확인할 수 없습니다.' }
    if (-not (Test-Path -LiteralPath $info)) { throw '기존 자동 한글화 모드 폴더가 없습니다. 설치 위치를 확인하세요.' }
    $text=Get-Content -LiteralPath $info -Raw -Encoding UTF8
    if ($text -notmatch 'Auto Korean Project') { throw '다른 모드 폴더에는 적용하지 않습니다.' }
    $version='unknown'
    if ($text -match 'version\s*=\s*"([0-9.]+)"') { $version=$Matches[1] }
    $backup=Join-Path $project ("BackUP\DST_Auto_Korean_installed_v"+$version+"_before_"+$preparedVersion+".zip")
    $files=@('modmain.lua','modinfo.lua','scripts\autoko_suigintou_reviewed.lua','scripts\autoko_rimuru_layout.lua','scripts\autoko_tree_layout.lua','scripts\autoko_tree_news.lua','scripts\autoko_images.lua')
    if (-not (Test-Path -LiteralPath $backup)) {
        $originalFiles=@($files | ForEach-Object { Join-Path $target $_ } | Where-Object { Test-Path -LiteralPath $_ })
        Compress-Archive -LiteralPath $originalFiles -DestinationPath $backup
    }
    foreach ($name in $files) {
        $destinationParent=Split-Path -Parent (Join-Path $target $name)
        if (-not (Test-Path -LiteralPath $destinationParent)) { New-Item -ItemType Directory -Path $destinationParent | Out-Null }
        Copy-Item -LiteralPath (Join-Path $source $name) -Destination (Join-Path $target $name) -Force
        if ((Get-FileHash -LiteralPath (Join-Path $source $name)).Hash -ne (Get-FileHash -LiteralPath (Join-Path $target $name)).Hash) { throw '적용한 파일의 확인에 실패했습니다.' }
    }
    Write-Host ('자동 한글화 게임 모드 '+$preparedVersion+' 적용 완료. start.bat를 다시 실행한 뒤 세계에 다시 입장하세요.')
    Write-Host ('교체 전 파일: '+$backup)
} catch { Write-Host ('적용 실패: '+$_.Exception.Message); exit 1 }
