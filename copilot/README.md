# automix-light — Copilot CLI 판

GitHub Copilot CLI(터미널에서 실행하는 `copilot`)용 aml 플러그인입니다. 스킬 8개를 사용하며, 작업 순서는 Claude Code 판과 같습니다(기획 → 구현 → 검증 → 기록 → 사용 후 개선). 대화는 한국어로 진행하고 문서도 한국어로 작성합니다.

> Copilot CLI **1.0.98**에서 설치, 스킬 목록, 안전망 훅, 사용량 기록을 확인했습니다(2026-10-19). VS Code의 Copilot Chat은 지원 대상이 아닙니다. 같은 플러그인을 읽을 수 있는지도 확인하지 않았습니다.

## 설치

[GitHub Copilot CLI](https://docs.github.com/en/copilot/how-tos/copilot-cli)(Copilot 구독 필요)와 Git이 필요합니다. 작업 지표를 기록하고 안전망 훅을 사용하려면 실행 가능한 Python 3이 필요합니다. Python 3이 없어도 작업은 진행할 수 있지만, 측정 결과는 `기록 없음`으로 표시되고 훅의 작업 차단 기능은 동작하지 않습니다.

```bash
git clone https://github.com/hyun-yang/automix-light.git
cd automix-light
copilot plugin marketplace add "$PWD/copilot"
copilot plugin install aml@automix-light
copilot plugin list            # aml@automix-light (v0.7.0) (enabled) 인지 확인합니다
```

**Windows 11**에서는 위 명령을 터미널(PowerShell)에서 실행하세요. `"$PWD/copilot"` 대신 `"$PWD\copilot"`를 사용합니다(PowerShell의 `$PWD`는 `C:\Users\...` 형태의 경로). 안전망 훅은 `python3`가 Microsoft Store 바로 가기일 경우 이를 건너뛰고 실제로 실행되는 `python`이나 `py -3`를 찾습니다. 준비물은 [루트 README의 "Windows 11에서 설치하기"](../README.md#windows-11에서-설치하기)를 참고하세요.

Windows 안전망 훅은 Windows PowerShell 5.1 또는 PowerShell 7에서 Python 3을 실행합니다. **훅 실행에는 Bash 설치나 PATH 변경이 필요 없습니다.** Linux/macOS에서는 기존 Bash 진입점을 사용하며, 두 진입점 모두 같은 Python 코드로 작업을 허용할지 판단합니다. Python이 없거나 입력을 해석할 수 없으면 기존 정책에 따라 작업을 그대로 허용하므로, 이때는 안전망이 작업을 막지 않습니다.

`hook errored`와 함께 로그에 `spawn bash ENOENT`가 보이면 이전 Bash 전용 훅 설정이 적용된 상태일 수 있습니다. `copilot plugin list`에서 로컬 마켓플레이스가 수정된 `copilot/`을 가리키는 Live Plugin이면 Copilot을 완전히 종료하고 새로 여세요. 복사된 설치본이거나 경로가 다르면 올바른 마켓플레이스를 등록했는지 확인한 뒤 다시 설치하세요.

```powershell
copilot plugin uninstall aml@automix-light
copilot plugin install aml@automix-light
```

새 세션에서 `/env`의 AML 훅 표시와 `/aml:doctor`의 실행을 확인하세요. `/env`에 훅이 표시되더라도 실제로 실행됐는지는 따로 확인해야 합니다. 이 저장소의 소스 변경이 기존 세션이나 복사된 설치본에 즉시 반영되지는 않습니다.

PowerShell이 npm의 `copilot.ps1` 실행을 막으면 `copilot` 대신 `copilot.cmd`를 사용하세요. 컴퓨터 전체의 실행 정책을 바꿀 필요는 없습니다.

Windows 개발 검증은 `python copilot/tests/test_guard_windows.py`로 실행합니다. 위험 명령을 실제로 실행하지 않고 훅에 입력만 전달해 허용·차단을 검사합니다. PowerShell 7이 없으면 해당 검사는 건너뛰며, 7에서 확인한 것으로 간주하지 않습니다.

go·doctor·status에서 작업 지표를 측정할 때도 `python3` → `python` → `py -3` 순서로 시도해 처음으로 작동하는 명령을 사용합니다. Windows에서 `python3`가 실패해도 `python`이나 `py -3`가 실행되면 측정을 계속합니다.

**`copilot/` 폴더를 등록하세요.** Copilot은 Claude Code용 마켓플레이스 파일도 읽습니다. `claude-code/` 폴더를 등록하면 Copilot CLI 판 대신 Claude Code 판이 설치됩니다. 마켓플레이스가 내려받은 폴더를 직접 읽으므로 해당 폴더를 삭제하거나 옮기지 마세요.

Copilot을 새로 열고 `/aml`을 입력했을 때 `/aml:go`처럼 플러그인 이름이 앞에 붙은 스킬 8개가 보이면 설치가 완료된 것입니다. 스킬을 실행하려면 `/aml:go`처럼 입력하거나 "남은 할 일 진행해 줘"처럼 말로 요청해도 됩니다. Copilot에는 `/new`(새 대화)·`/review`(코드 리뷰) 같은 기본 명령이 따로 있으니, aml 스킬은 꼭 `/aml:new`처럼 `aml:`을 붙여 부르세요.

설치 상태를 더 자세히 확인하려면 Copilot 대화에서 `/env`를 입력합니다. **Custom Agents**에 `verifier`·`test-writer`, **Hooks**에 `preToolUse: 1 hook (sources: aml)`이 표시되면 검증·테스트 작성 에이전트와 안전망 훅이 활성화된 것입니다.

## 스킬

| 스킬 | 하는 일 | Claude Code 판 | Codex 판 |
|---|---|---|---|
| `/aml:new` | 질문과 답변으로 `intent.md`·`spec.md`·`task.md`·`progress.md` 작성 (구현은 하지 않음) | `/aml:new` | `$aml:new` |
| `/aml:go` | `task.md`의 작업을 순서대로 구현·검증하고 결과를 기록한 뒤 작업별로 커밋 | `/aml:go` | `$aml:go` |
| `/aml:review` | 커밋 전에 버그, 보안 문제, 요구사항 충족 여부 점검 (코드는 수정하지 않음) | `/aml:review` | `$aml:review` |
| `/aml:next` | 사용 중 발견한 문제와 필요한 기능을 다음 작업이나 새 기획으로 정리 | `/aml:next` | `$aml:next` |
| `/aml:rule` | 같은 실수를 두 번 하면 예방 규칙을 `AGENTS.md`나 규칙 카드(`.agents/skills/`)에 작성 | `/aml:rule` | `$aml:rule` |
| `/aml:status` | 진행 상황과 시간·토큰·AI 크레딧 요약 | `/aml:status` | `$aml:status` |
| `/aml:doctor` | 작업 시작 전 준비 상태 점검 (파일은 수정하지 않음) | `/aml:doctor` | `$aml:doctor` |
| `/aml:test` | 구현 코드를 보지 않은 도우미가 테스트를 먼저 작성해 잠금. 구현 후에는 테스트가 오류를 잡아내는지 확인하고 잠금을 해제 (선택 사항이지만 보통 권장) | `/aml:test` | `$aml:test` |

프로젝트 안내 파일은 `AGENTS.md`입니다(Codex 판과 같은 파일). Copilot은 세션을 시작할 때마다 `AGENTS.md`와 `CLAUDE.md`를 함께 읽습니다.

## 알아 둘 점

- **위험한 작업 차단** — Claude Code 판처럼 aml 안전망 훅이 `.env` 커밋, 버그 수정 중 테스트 파일 변경, `/aml:test`로 잠근 테스트 변경, 강제 푸시·하드 리셋·대량 파일 삭제를 막고, 차단 이유와 해결 방법을 화면에 보여 줍니다. 다만 훅이 제한 시간(10초) 안에 끝나지 않으면 Copilot은 작업을 차단하지 않습니다. 되돌리기 어려운 작업은 사용자도 한 번 더 확인하세요. 차단 기능을 끄려면 프로젝트의 `.aml/config.yaml`에 `guard: "off"`를 설정합니다.
- **독립 확인** — `/aml:go`가 끝날 때 별도의 검증 에이전트(`verifier`)가 완성 기준을 충족하는지 확인합니다. 실제로 검증을 맡겼을 때만 `progress.md`에 "독립 확인"이라고 기록하고, 맡기지 못하면 "자체 확인"이라고 기록합니다.
- **사용량 측정** — Copilot 세션 기록(`~/.copilot/session-state/`)에서 현재 작업에 쓴 토큰과 AI 크레딧을 읽습니다. Copilot이 직접 기록한 숫자라 화면 끝에 나오는 `Tokens`·`AI Credits`와 같습니다. 현재 세션을 확실히 찾지 못하거나 작업 도중 세션이 바뀌었으면 `측정: 기록 없음`으로 표시하고, 다른 세션의 값으로 채우지 않습니다. 달러 비용은 단가를 확인한 모델만 계산하고, 나머지는 "비용 미산정"으로 표시합니다. 자세한 기준은 [작업 지표 측정 기준](aml/references/telemetry.md)을 참고하세요.
- **Langfuse 전송** — Copilot 판 첫 버전에서는 지원하지 않습니다.

## 다른 도구에서 진행하던 프로젝트를 옮길 때

계획·기록 파일은 세 도구에서 형식이 같으므로 새로 기획할 필요가 없습니다.

| 어디서 → 어디로 | 할 일 |
|---|---|
| Codex → Copilot | 없음. 같은 `AGENTS.md`와 `.agents/skills/`를 씁니다. 바로 `/aml:go` |
| Claude Code → Copilot | `AGENTS.md`만 만듭니다(아래 순서). `.claude/skills/`의 규칙 카드는 Copilot도 읽으니 옮기지 않습니다 |
| Copilot → Codex | 없음. 바로 `$aml:go` |
| Copilot → Claude Code | `CLAUDE.md`만 만듭니다. [Claude Code 판 안내](../claude-code/README.md#codex에서-진행하던-프로젝트를-claude-code로-옮길-때)에 따라 같은 절차로 진행합니다 |

Claude Code에서 진행하던 프로젝트를 Copilot으로 옮길 때:

1. 프로젝트 폴더에 `spec.md`·`task.md`·`progress.md`가 있고, `CLAUDE.md`의 "확인하는 법"에 실행·테스트 명령이 있는지 확인합니다.
2. `AGENTS.md`가 **없을 때만** Copilot에 이렇게 요청합니다: "spec.md·task.md·progress.md는 그대로 두고, CLAUDE.md의 내용(특히 확인하는 법)을 옮겨서 aml의 AGENTS 템플릿 형식에 맞춰 AGENTS.md만 만들어 줘. 다른 파일은 바꾸지 마."
3. `/aml:doctor`로 점검합니다.
4. `/aml:go`로 이어서 진행합니다.

`AGENTS.md`가 이미 있으면 그대로 두고, `CLAUDE.md`와 다른 점이 있으면 어느 쪽이 맞는지 확인해 직접 수정합니다. Copilot은 두 파일을 함께 읽기 때문에 내용이 서로 어긋나면 어떤 지시를 따라야 할지 혼동할 수 있습니다. `REVIEW.md`는 세 도구에서 함께 사용합니다. 한 번에 한 도구만 사용하고, 전환하기 전에 커밋해 두세요. 자세한 내용은 [도구 전환 안내](aml/references/switching.md)를 참고하세요.

## 테스트 (저장소 수정 시)

```bash
bash copilot/tests/test-templates.sh   # 세 판의 공통 템플릿 5개 일치 여부 확인
bash copilot/tests/test-guard.sh       # Copilot 입력 형식에 따른 안전망 훅의 차단·허용 동작 확인
python3 copilot/tests/test_observe.py  # 측정·요약 숫자 검사
bash copilot/tests/test-package.sh     # 패키지 구조 (copilot 명령이 있으면 격리 설치와 스킬 목록까지)
```

저장소를 수정할 때는 bash에서 이 테스트를 실행하세요. Windows에서는 Git for Windows에 포함된 **Git Bash**를 사용하세요. 플러그인을 설치만 할 때는 이 테스트를 건너뛰어도 됩니다. 자세한 주의 사항은 [루트 README의 "테스트"](../README.md#테스트)를 참고하세요.
