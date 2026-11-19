# `target-partition.json` (`target-partition-v1`)

분석 대상의 dev / held-out 분할과 계보(명세 §5.9). 사람 커밋으로만 바꾸며 `history`는 append-only다.

- 식별은 slug가 아니라 `(origin.repo_id, origin.revision, tree_digest)`. 같은 `repo_id`·같은 `tree_digest`·`derived_from`으로
  held-out이 전파된다. 미등록 대상은 거부(allowlist, fail-closed).
- `ever_dev`/`ever_heldout`는 이력에서 재계산하며 플래그 불일치·과거 행 변경은 `PARTITION_HISTORY_REWRITTEN`,
  dev 노출 대상의 held-out 행 추가는 `PARTITION_DEV_REENTRY`(모든 번들·held-out 평가 중단).
- **초기 상태는 빈 allowlist**(`targets: []`)다: 등록 전에는 모든 run이 `WIKI:TARGET_UNRESOLVED`로 거부된다. 실제 대상 등록
  (origin·revision·tree digest·현재 분할·이력)은 owner 결정 사항이다 — 예컨대 PyGoat는 과거 held-out 측정과 이후 탐색적 사용이 모두
  있어 등록 시 `ever_dev`/`ever_heldout` 이력을 owner가 확정해야 한다.
