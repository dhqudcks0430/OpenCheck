# Held-out 사전등록 평가 manifest

`heldout-eval-manifest-v1`(명세 §5.10)의 위치다. 대상 corpus에 **처음 접근하기 전에** 사람이 커밋한다.

```
HM-<4자리>.json               # 불변 manifest(커밋 후 한 바이트도 바뀌지 않음; 변경 시 사전등록 불인정)
HM-<4자리>.disclosure.jsonl   # append-only 공개 이력 {seq, event, actor_role, run_id, commit, purpose}
```

- 사전등록 판정: manifest를 처음 추가한 커밋이 그 대상의 모든 `CORPUS_ACCESSED`·`LABELS_ACCESSED`·`RUN_STARTED` 기록과 run의
  `launch_commit`의 조상이어야 한다(git ancestry). 아니면 `HELDOUT:NOT_PREREGISTERED` → 결과는 `exploratory`.
- `ever_dev` 대상(같은 origin·tree digest·`derived_from` 파생 포함)은 manifest 작성·평가 불가(`HELDOUT:TARGET_EVER_DEV`).
- 평가 launcher(`opencheck.memory.heldout.launch_heldout_access`)가 접근 **직전에** disclosure 행을 추가한다.
  과거 행 수정·삭제는 `HELDOUT:DISCLOSURE_LOG_REWRITTEN`(그 manifest 측정 전부 `exploratory`).
- 첫 manifest 작성은 해당 실험 유닛(코디네이터)이 한다. 현재 manifest 0개.
