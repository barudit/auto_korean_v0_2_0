name = "자동 한글화 - 로컬 번역 (개발판)"
description = "검수한 번역을 재사용하고 새 문구는 로컬 모델로 초벌 번역해 검수를 기다립니다. 별도 번역 프로그램 실행 필요."
author = "Auto Korean Project"
version = "0.2.0"
api_version = 10
dst_compatible = true
client_only_mod = true
all_clients_require_mod = false
server_only_mod = false

-- Capture a reference before most Workshop mods register their strings.
priority = 100000

configuration_options = {
    {
        name = "scope", label = "번역 대상", hover = "모드에서 추가/변경한 문자열을 우선 번역합니다.",
        options = {
            {description = "모드 문자열 위주", data = "new"},
            {description = "지원되는 모든 외국어 문자열", data = "all"},
        },
        default = "new",
    },
    {
        name = "ui", label = "등록된 UI 문자열", hover = "STRINGS.UI도 검사합니다. 직접 작성된 UI나 채팅은 제외됩니다.",
        options = {{description = "켜기", data = true}, {description = "끄기", data = false}},
        default = true,
    },
    {
        name = "characters", label = "캐릭터 조사 대사", hover = "모드 캐릭터 및 아이템의 등록된 조사 문구를 포함합니다.",
        options = {{description = "켜기", data = true}, {description = "끄기", data = false}},
        default = true,
    },
}
