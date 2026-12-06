---
description: spec.md / task.md / progress.md 를 바탕으로 진행 상황과 지표를 쉬운 말로 요약한다. 읽기 전용.
allowed-tools: Read, Glob, Grep, Bash, AskUserQuestion
---

# /aml:status — 진행 상황 확인

**Python 실행 명령 선택:** `python3 -c "import sys; print(sys.version_info[0])"` → `python -c "import sys; print(sys.version_info[0])"` → `py -3 -c "import sys; print(sys.version_info[0])"` 순서로 실제 실행한다. 출력이 `3`이고 종료 코드가 0인 첫 명령을 고른다. 아래의 `<파이썬>`은 고른 명령(`python3`, `python`, `py -3`)으로 바꾸어 실행한다. Windows에서는 Microsoft Store 바로 가기가 있어도 실행에 실패할 수 있다.


프로젝트 루트의 spec.md, task.md, progress.md 를 읽는다(intent.md 와 REVIEW.md 가 있으면 그것도). 셋 다 없으면 /aml:new 부터 하라고 알린다. 아무것도 고치지 않는다.

보고(한국어로, 쉬운 말로):

- **어디까지 왔나** — 완성 기준 몇 개 중 몇 개 확인됨, 할 일 몇 개 중 몇 개 끝남, 가장 최근 작업 한 줄
- **막힌 것** — progress.md 에 막힌 것이 적혀 있으면 그 내용과 사용자가 답해 줘야 할 질문
- **지표** — 아래 참고
- **다음에 할 일** — 할 일이 남았으면 /aml:go, 다 끝났으면 직접 써 보고 /aml:next, 커밋 전이면 /aml:review

## 지표

각 숫자가 무엇을 뜻하는지 한 줄씩 설명한다. 초보자에게 숫자만 보여 주지 않는다.

먼저 측정 줄을 합산한다(실행 가능한 Python 3이 없으면 이 줄만 건너뛴다):

```bash
<파이썬> "${CLAUDE_PLUGIN_ROOT}/scripts/observe.py" summary progress.md
```

출력을 그대로 보여 준 뒤, 파일에서 셀 수 있는 것을 덧붙인다.

- **완성 기준 통과** — spec.md 의 `- [x]` / 전체. "이 목록이 다 체크되면 다 만든 것입니다."
- **되풀이 지적** — progress.md 의 최근 리뷰 줄 3개(`- 리뷰: 중요 N · 사소 M`)를 나란히 보여 준다. 중요한 지적의 수가 줄고 있으면 그 사실을 알려 준다.
- **막힌 횟수** — progress.md 에서 막힘 기록의 개수. 같은 것에 두 번 이상 막혔으면 `/aml:rule` 을 권한다.
- **며칠째** — intent.md 의 가장 오래된 날짜부터 오늘까지. "처음 생각한 지 N일째입니다."
- **규칙 카드** — `.claude/skills/*/SKILL.md` 개수. 0개면 아직 규칙을 만들지 않았다는 뜻이지 잘못된 건 아니다.

## 마지막 — 퀴즈 제안

원하면 **퀴즈**: 지금까지 만든 것에 대한 쉬운 질문 3개쯤으로, 사용자가 다른 사람에게 설명할 수 있는지 확인한다. 흐름을 놓치지 않는다는 건 코드를 읽는 게 아니라 이해했는지 확인하는 것이다.
