# GitHub 자동 업데이트 배포

연결 저장소: https://github.com/barudit/auto_korean_v0_2_0

## 가장 간단한 배포

1. `publish_release.bat`를 실행합니다.
2. 같은 폴더의 `publish`에 `dst_auto_korean.zip`과 `update.json` 두 파일이 생깁니다.
3. GitHub 저장소의 **Releases → Draft a new release**에서 태그 `v0.2.5`로 정식 릴리스를 만들고 두 파일을 모두 첨부합니다. 자동 제공되는 Source code ZIP은 이 업데이트 파일을 대신하지 않습니다.
4. 다음부터 `start.bat`는 설치된 프로그램보다 높은 정식 릴리스가 있으면 자동 다운로드·검증·백업·적용하고 새 프로그램을 실행합니다.

최초 한 번은 자동 업데이트가 들어간 0.2.5를 사용해야 합니다. 기능이 없는 0.2.4 이하가 스스로 업데이트 기능을 얻을 수는 없습니다. 코드를 Code 화면에 올리는 것만으로 자동 배포되지 않으며, **정식 Release에 두 첨부 파일이 있어야 합니다**. 공개 저장소·공개 릴리스 기준이며 비공개 저장소의 로그인 토큰은 포함하지 않습니다.

## 다음 버전 만들기

`version.json`의 버전을 올린 뒤 배포 버튼을 실행하세요. 예를 들어 0.2.6으로 바꾸면 ZIP 안의 게임 모드 버전도 맞춰 만듭니다. 파일 내용만 바꾸고 버전 번호를 유지하면 같은 버전 사용자에게 재설치하지 않습니다.

동봉한 `.github/workflows/release.yml`도 저장소 루트에 올리면 `v0.2.6` 같은 태그를 push할 때 GitHub에서 검사를 거쳐 두 첨부 파일과 Release를 자동으로 만듭니다. Actions의 **Publish Auto Korean release → Run workflow**에 새 버전을 입력하는 방법도 지원합니다. 이 작업에서 원격 저장소에 push하거나 릴리스를 게시하지는 않았습니다.

## 보존과 복구

- 원문/확정 번역 메모리와 학습 가중치는 실행 환경 밖의 기존 프로젝트 위치를 유지합니다.
- 용어 사전, 화자 설정, 학습/표시 설정, 업데이트 저장소 설정과 Git 작업 기록은 덮어쓰지 않습니다.
- 프로그램이나 학습이 실행 중이면 먼저 다운로드만 하고 다음 시작에 적용합니다.
- 다운로드와 각 파일의 SHA-256을 확인하고 적용 전 파일은 프로젝트 `BackUP`에 이전 버전 이름으로 보관합니다. 이 검사는 파일 손상 확인이며 별도 코드 서명을 뜻하지 않습니다.
- 적용 중 오류가 나면 이전 파일을 복구합니다. 강제 종료 뒤 남은 작업도 다음 시작에 복구합니다.
- 인터넷 오류, 릴리스 없음, 같은 버전/낮은 버전이면 현재 프로그램을 계속 사용합니다.
- 게임 설치 폴더와 창작마당 원본 모드는 자동 업데이트로 교체하지 않습니다. 준비된 게임 모드는 `apply_game_mod.bat`로 별도 적용합니다.

버전 확인만 하려면 `check_updates.bat`를 실행합니다. 설정은 `companion/update_settings.json`입니다.

GitHub 공식 참고: [Release API](https://docs.github.com/en/rest/releases/releases#get-the-latest-release), [Actions 워크플로](https://docs.github.com/en/actions/tutorials/create-an-example-workflow).
