# Wiki proposals (격리 위치, `agent_proposed`)

Consolidator가 만든 LLM-Wiki 자기진화 제안의 **유일한** 쓰기 위치다(명세 §5.7, S-B1, D-6). 권위 Wiki(`policy/data/recipes/`,
`PITFALLS.md`, `experiments/units/`)가 아니며 ④ loader는 이 디렉터리를 읽지 않는다.

```
WP-<4자리>/
  proposal.json   # WikiProposalV1 — provenance="agent_proposed", status HELD | READY_FOR_REVIEW, validated_on=exploratory_only
  preview.diff    # 호스트가 결정론적으로 렌더링한 권위 경로 diff(사람 검토용)
  binding.json    # PromotionBindingV1 — proposal/base/applied-diff/gate-result hash 결속
```

- 생성: `opencheck.memory.run_consolidation`(게이트 통과 `READY_FOR_REVIEW`·회귀 미측정 `HELD`만 저장, 거부는 보고만).
- 승격: owner 승인 PR(head 커밋 승인) + `wiki-promotion-verify`(재게이트·applier 재적용·diff 대조) + 사람 머지로만(§5.8).
  applier의 권위 쓰기는 브랜치 보호·owner 필수 리뷰가 저장소에 적용될 때까지 **비활성**이다(§10-8).
- 상세 계약: [명세](../../design/infra/self-evolution.md) §5.6–§5.8.
