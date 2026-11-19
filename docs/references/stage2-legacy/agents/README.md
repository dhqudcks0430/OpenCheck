# Stage 2 반복 확정 루프 — 에이전트 역할 문서 (참고 자료)

Stage 2는 Stage 1이 낸 후보 취약점을 **격리된 샌드박스에서 재현 시도**해 진짜인지 최종 판별한다
(코어 밖 선택 확장, [static-domain-analysis §12](../../../design/README.md)).
그 안의 반복 루프는 네 역할로 나뉜다. 런타임 권위는 Python 프롬프트 빌더와 typed wire이고
([runtime-agent-loop.md](../runtime-poc/runtime-agent-loop.md)의 `*OutputV1` 계약이 유일한 기준),
이 디렉터리의 문서는 같은 역할·입출력 계약을 **사람이 검토할 수 있게** 설명한다. 계약 필드는 복사하지 않고
런타임 루프 문서로 링크한다.

```
후보 + 근거(Stage 1) ─▶ ③ Planner ─▶ ④ Validation ─▶ ⑤ Execution(결정론 호스트) ─▶ ⑥ Evaluation ─┐
                           ▲                                                                          │
                           └───────────────── feedback / 차기 보정 ────────────────────────────────┘
                                                                        └▶ 예산 소진·확정·반증 시 종료
```

| # | 역할 | 문서 | 할 수 **없는** 것 |
|---|---|---|---|
| ③ | Vulnerability Reproduction Planner | [vulnerability-reproduction-planner.md](vulnerability-reproduction-planner.md) | 실행, admission, verdict |
| ④ | Plan Validation Agent | [plan-validation-agent.md](plan-validation-agent.md) | approval, finding 판정 |
| ⑤ | Action Execution Agent (결정론 호스트 서비스) | [action-execution-agent.md](action-execution-agent.md) | 모델 호출, rewrite, retry, 의미 판단 |
| ⑥ | Security Evaluation Agent | [security-evaluation-agent.md](security-evaluation-agent.md) | 실행, graph write, 최종 라벨 |

## Co-RedTeam 원형과의 차이 (하드닝)

이 역할들은 Co-RedTeam 논문의 Planner/Validation/Execution/Evaluation 루프에서 왔지만, OpenCheck은
임의 OSS를 안전하게 다루기 위해 다음을 바꿨다. 각 문서는 **하드닝된 형태**를 기준으로 쓴다.

1. 모델이 raw Bash/Python을 짜지 않는다 — **호스트 등록 Adapter template + parameters**만 고른다.
2. Execution은 모델 에이전트가 아니라 **결정론 호스트 서비스**다 (모델 호출·재시도·의미 판단 없음).
3. 샌드박스는 `--network=none` 도커이며, host admission을 통과한 opaque handle 하나만 실행한다.
4. hidden `thought` 대신 bounded `decision_summary`를 쓰고, cross-run memory를 쓰지 않는다.
5. 판정은 typed 3분류(`CONFIRMED`/`REFUTED`/`UNOBSERVABLE`,
   [heldout-dynamic-verification](../heldout-dynamic-verification/detailed-spec.md))로 돌아간다.

**현행 계약 아님.** 옛 Stage II 구현 코드(`src/agent_workflow/stage_ii/`)는 백업 브랜치
`feat/working-security-graph-phase0`에 있고, 새 Stage 2 실행 경계 계약은 아직 정의되지 않았다.
