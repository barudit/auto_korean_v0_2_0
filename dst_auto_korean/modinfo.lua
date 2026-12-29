name = "자동 한글화 - 로컬 번역 (개발판)"
description = "세계 입장 시 문구를 자동 번역합니다. 새 초벌 표시·조건부 초벌 학습·이미지 글자 번역을 지원하며 별도 start.bat 실행이 필요합니다."
author = "Auto Korean Project"
version = "0.5.3"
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
        name = "ui", label = "화면 문구", hover = "등록된 UI와 직접 표시된 전용 화면 문구를 번역합니다. 채팅·입력창은 제외합니다.",
        options = {{description = "켜기", data = true}, {description = "끄기", data = false}},
        default = true,
    },
    {
        name = "characters", label = "캐릭터 대사", hover = "등록된 조사·알림·행동 실패 대사를 함께 번역합니다.",
        options = {{description = "켜기", data = true}, {description = "끄기", data = false}},
        default = true,
    },
}
