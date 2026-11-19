# Orchestration 모델과 외부 검토 계약

[AGENTS.md](../../AGENTS.md)의 상세 규칙이다. 해당 작업을 수행할 때 함께 따른다.

## Orchestration 개발 모델 계약

Orca orchestration으로 개발 작업을 조정할 때 다음 목표 dispatch profile을 사용한다.

| 역할 | Agent/model | Effort |
| --- | --- | --- |
| 메인 session | Codex configured default (`Daybreak-Blue`) | medium |
| 코드 구현 | Codex native `executor` (`gpt-6.1-sol`) | medium |
| 설계 검토 | Codex native `architect` (`gpt-6.1-sol`) | xhigh |
| 계획 수립 | Codex native `planner` (`gpt-6.1-sol`) | high |
| 빠른 코드 탐색 | Codex native `explore` (`gpt-6-luna`) | low |
| 완료 검증 | Orca external Claude Sonnet 5.5 (`claude-sonnet-5-5`) | high |

Codex native role의 실제 실행 설정은 대응 `~/.codex/agents/<role>.toml`과 launch receipt가 결정한다.
위 표는 요청할 목표 override다. native surface가 override를 지원하지 않거나 installed TOML과 목표가
다르면 실제 설정을 거짓으로 표시하지 않는다. exact profile이 필수인 작업은 mismatch를 configuration
gap으로 보고 dispatch하지 않으며, 일반 작업은 실제 설정을 보고하고 계속할 수 있다. 사용자가 다른
model이나 effort를 명시하면 해당 dispatch에 한해 사용자 지정값이 우선한다.

이 파일은 medium/high-risk review에 한해 task-owned staged diff와 review에 필요한 비민감 계획 문서를
Orca Claude worker로 전송하는 standing authorization이다. 다음 자료는 이 authorization에 포함되지 않는다.

- credential, secret와 개인 식별 정보
- sealed oracle, private evaluation fixture와 answer key
- raw model/provider response
- 다른 session이 소유한 dirty/staged/untracked path
- `.orca/`, `.omx/`, runtime state와 local trace

필요한 review 입력에 제외 대상이 있으면 sanitized projection만 제공한다. 의미 있는 review가 sanitized
입력으로 불가능하면 외부 전송을 중단하고 review gate 미충족으로 보고한다.

완료 검증은 Codex native `verifier`의 model 설정을 바꾸지 않는다. Orca가 별도 Claude worker를
시작하고 다음을 모두 확인한 경우에만 Claude Sonnet 5.5 review 계약을 충족한다.

- `launch.requested.agent == claude`
- `launch.requested.model == claude-sonnet-5-5`다.
- `launch.requested.effort == high`
- `launch.effective`가 같은 agent/model/effort를 보고한다.
- `worker-show.result.worker.startOptions.launch.effective`와 실제 terminal launch argv가 Claude
  Sonnet 5.5/high를 가리킨다. runtime이 별도 `resolvedModel` 또는 provider metadata를 제공하면
  그것도 일치해야 한다.

`sonnet` alias만으로 5.5를 확정하지 않는다. version을 확인할 수 없거나 다르면 다른 model로 자동
대체하지 않고 계약 미충족으로 보고하고 리뷰를 중단하지는 않는다.

coordinator는 reviewed staged-diff fingerprint, dispatch ID, requested/effective profile과 resolved-model
evidence를 완료 보고에 기록한다. work item이 있는 작업은 같은 증거를 work item에도 남긴다.

- high-risk 계획 review가 미충족이면 구현을 시작하지 않는다.
- medium/high-risk 최종 diff review가 미충족이면 편집과 로컬 검증을 완료할 수 있지만 최종 commit은
  보류한다.
- 사용자가 reviewer 변경이나 review waiver를 명시한 경우에만 예외를 적용한다.

Claude reviewer는 read-only다. Codex가 repository write, factual validation, finding disposition,
재검증과 commit을 소유한다.

### Manual cross-model workflow와의 구분

`$opencheck-cross-model-workflow start|resume|review`는 별도의 역사적 수동 workflow다. 이 skill은
**user explicitly invokes**한 경우에만 사용하며, **automatic hook**이나 이 파일의 Orca review gate로
활성화하지 않는다. 해당 workflow에서는 **Claude is read-only**이고 Codex가 모든 write와 사실 검증을
소유한다. 기존 문서의 “기본·필수 외부 Claude workflow 없음”은 이 수동 skill과 retired Sendbird gate를
설명한다. 이 파일이 새로 정한 Orca Sonnet 5.5 staged-diff review와는 별개다.
