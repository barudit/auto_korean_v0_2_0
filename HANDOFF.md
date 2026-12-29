# Codex Cloud 인수인계

## 진행 상황

로컬 기준은 0.5.3 개발판이다. 이전 준비 당시 GitHub main의 커밋은 c4746da였다. 기존 대화, 로컬 목표와 사용자 학습 상태는 Git에 포함되지 않는다.

- 0.2.x에서 Windows 설치, 로컬 번역과 자동 업데이트를 구성했다. 0.2.9에서 묶음 처리와 요청 우선순위를 개선했다.
- 0.3.0~0.3.4에서 초벌과 정밀 번역, 화자와 용어, 자체 학습 제한, OCR과 화면 맞춤, 복구와 현황판을 추가했다.
- 0.3.5~0.4.9에서 게임 용어, 다국어 대응, 조사와 수치, 화자 표현, 이어 학습과 검수 번역 우선 응답을 개선했다.
- 0.5.0~0.5.2에서 첫마디 학습, 초벌 복구, 무관한 안내 문구 차단을 추가했다. 0.5.3은 검수 예문과 초벌의 추출 순서를 분리했다.
- 0.5.3 로컬 검사 211건 통과. 예열 후 32건 첫 응답 중앙값은 약 308ms였다. 두 번째 학습 후보 chrF 5.45는 기존 11.26보다 낮아 승격하지 않았다. 1.0.0 안정판 판정은 보류 중이다.

## 구조

| 위치 | 역할 |
| --- | --- |
| dst_auto_korean/ | 게임용 Lua 모드, 화면 처리와 통신 |
| companion/bridge.py | 로컬 요청, 대기열, 초벌과 정밀 번역 |
| companion/translation_memory.py, reviewed_bootstrap.py | 검수와 초벌 자료 |
| companion/phrase_learner.py, game_catalog.py, refinement.py | 화자, 용어, 후보 비교 |
| companion/train_local.py, training_stream.py, self_training.py | 학습과 예문 추출 |
| companion/bilingual_score.py, learning_control.py | 문장 대응 평가와 복구 |
| companion/image_translation.py, dashboard.py | OCR과 현황판 |
| tests/, dev/ | 자동 검사와 별도 평가 도구 |
| CHANGELOG_*, QA_REPORT_* | 버전별 변경점과 검증 내역 |

## 클라우드 시작

GitHub 접근을 승인한 뒤 [Codex Cloud](https://developers.openai.com/codex/cloud/)에서 이 저장소를 연결한다. 설치 스크립트가 포함된 브랜치를 사용한다. Linux와 Python 3.11 또는 3.12를 권장한다. [환경 설정](https://developers.openai.com/codex/cloud/environments/)에서 설치 명령은 아래 첫 줄이다. 두 번째 줄은 이후 작업 중 검사할 때 쓴다.

```sh
python3 dev/cloud_setup.py
.venv-cloud/bin/python -B dev/cloud_check.py
```

기본 설치는 Lupa와 Pillow를 사용하고 Python 단위 검사, Lua 5.1과 LuaJIT 모의 검사를 수행한다. 신경망 검사는 설치 명령에 `--neural`을 붙인다. `--runtime`은 번역기와 OCR 의존성까지 설치하는 선택 사항이다. 설치 때는 패키지 다운로드가 필요하며 두 선택 사항은 PyTorch CPU 저장소에도 접근한다. 기본 검사는 API 키가 필요 없다.

클라우드 검사에서는 게임 스크립트가 필요한 검사 모듈을 건너뛴다. 검수 원본, DB, 언어 팩, 게임 자산, Python 설치 파일, 배포 ZIP은 포함하지 않는다. 게임 자료 기반 검사와 실제 성능 평가는 로컬에서 수행한다. Windows 배치 파일을 클라우드에서 실행하지 않는다. 소스만으로 생성한 ZIP을 기존 설치본 위에 덮어쓰지 않는다.

## 다음 단계

dev/rank_trial.py는 이전 직전 시작한 대사 후보 비교 실험이다. 로컬 게임 자료와 검수 DB에 의존한다. 결과를 검증하기 전에는 서비스에 연결하지 않는다. 신규 대사 정확도, 어투, 누락, 응답 시간, 재학습 효과와 안정성을 비교한 뒤 1.0.0을 준비한다.

모바일에서 맡길 작업 예시

“AGENTS.md와 HANDOFF.md를 읽고 자동 번역 후보 선택을 개선해 줘. 클라우드에서 가능한 검사를 수행하고 로컬에서 확인할 항목은 알려 줘. 승인 전에는 커밋과 푸시를 하지 마.”
