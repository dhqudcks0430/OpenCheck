# Git 작업과 커밋 규칙

[AGENTS.md](../../AGENTS.md)의 상세 규칙이다. 해당 작업을 수행할 때 함께 따른다.

## Git worktree와 작업 시작 검사

구현 session은 가능하면 목적별 branch와 별도 worktree를 사용한다. `main`, `main-integration`, release
branch와 그에 준하는 기준 branch에는 사용자의 명시적 요청 없이 직접 commit하지 않는다.

작업 시작 시 다음을 확인한다.

1. worktree 절대 경로
2. branch와 HEAD
3. staged 변경
4. modified, deleted와 untracked 경로
5. 이번 session이 소유할 파일과 기존 변경이 겹치는지 여부

시작 시점의 상태를 기준선으로 보존한다. 이후 발견한 untracked 파일도 현재 session이 직접 만들거나
소유권을 인수했다고 확인하기 전에는 이번 작업 산출물로 간주하지 않는다.
## Git index 소유권

- 하나의 worktree에서는 지정된 한 top-level session만 Git index와 commit을 관리한다.
- index 소유자는 작업 시작 보고나 work item에 명시한다.
- index 소유자는 첫 staging 전에 `git diff --cached --name-status`와 staged patch fingerprint를 기록하고,
  실제 staging 직전에 동일한지 다시 확인한다. 다르면 다른 session 변경으로 보고 staging을 중단한다.
- index 소유자가 불명확하거나 다른 session이 index를 사용 중이면 편집·검증은 진행할 수 있지만
  stage와 commit은 보류한다.
- 별도 worktree는 별도 index를 가지므로 독립 commit이 가능하다. 같은 파일을 여러 worktree에서
  수정할 때는 통합 순서를 조정한다.
- 다른 session의 staged 변경을 포함, unstage, restore, stash, reset 또는 clean하지 않는다.
- 기존 commit을 amend하지 않는다. 사용자가 명시적으로 요청한 경우에만 예외다.
## 로컬 commit 규칙

### Commit 시점

- 사용자가 요청한 구현·수정은 검증 가능한 작업 단위가 끝나면 해당 변경만 로컬 commit한다.
- 매 작업 단위마다 commit 허가를 다시 묻지 않는다.
- 사용자의 commit 금지, 별도 시점 또는 commit 단위 지정이 우선한다.
- 조사·읽기 전용 검토는 commit하지 않는다.
- 요청된 문서가 산출물인 경우 내용, 참조 링크와 whitespace 검증 후 commit한다.
- 미완료 작업을 검증 완료처럼 commit하지 않는다.
- 보존 목적의 `wip:` commit은 사용자가 요청한 경우에만 만든다.

로컬 commit 권한에는 push, merge, rebase, tag, release 또는 remote branch 생성이 포함되지 않는다.

### Commit 단위와 메시지

- 한 commit은 하나의 변경 목적을 가진다.
- 동작에 필요한 구현, 의미 있는 회귀 테스트, 현재 기능 문서와 필수 생성 산출물을 함께 포함한다.
- 독립적으로 검증할 수 없는 schema migration, import, rename, package 이동은 임의로 나누지 않는다.
- 파일 수나 경과 시간만으로 commit을 나누지 않는다.
- 메시지는 `type(scope): summary` 형식을 사용한다.
- 허용 type은 `feat`, `fix`, `refactor`, `docs`, `test`, `chore`다.
- component 변경에는 scope를 사용한다. repository 전체 변경에는 `type: summary`를 허용한다.
- 필요한 경우 본문에 변경 이유, 검증 명령·결과와 남은 제한을 기록한다.

### 기존 변경 보호와 staging

- 작업 시작 전부터 modified, deleted, staged 또는 untracked였던 파일 전체를 자동 stage하지 않는다.
- 현재 변경 hunk가 분리되고 의존성이 충족될 때만 해당 hunk나 경로를 포함한다.
- 분리할 수 없으면 commit을 보류하고 통합 담당자에게 경로, 의존성과 검증 결과를 남긴다.
- `git add .`, `git add -A`, `git commit -a`를 사용하지 않는다.
- `git commit --no-verify`를 사용하지 않는다.
- 소유한 경로나 직접 확인한 hunk를 명시해 stage한다.
- 시작 전부터 dirty인 파일에서 hunk를 분리해야 하면 별도 clean worktree를 우선한다. 불가피한 경우
  검토한 patch를 `git apply --cached --check`로 검사한 뒤 `git apply --cached`로 stage한다. 자동화
  session에서 interactive `git add -p`에 의존하지 않는다.
- `.orca/`, `.omx/`, agent runtime state, cache, 임시 trace, raw model response와 local orchestration
  artifact는 작업이 tracked artifact로 명시하지 않는 한 stage하거나 commit하지 않는다.
- hook이나 generator가 파일을 바꾸면 소유 경로만 다시 검토·stage하고 검증을 반복한다.

### Commit 직전 검사

commit 직전에 다음을 모두 확인한다.

1. branch와 HEAD가 예상한 기준과 일치한다.
2. index가 작업 시작 뒤 다른 session에 의해 변경되지 않았다.
3. `git diff --cached --name-status`에 소유한 파일만 있다.
4. `git diff --cached --check`가 통과한다.
5. 실제 staged diff를 전부 읽었다.
6. staged 변경만으로 구현·테스트·문서·생성 산출물이 완결된다.
7. 관련 test, lint, typecheck와 build가 통과한다.
8. 위험도별 필수 review가 완료됐다.

working tree의 unstaged 또는 untracked 파일에 의존해 통과한 검증을 commit 검증으로 사용하지 않는다.
medium/high-risk 변경은 commit 후보만 담은 staged diff를 review 대상으로 사용한다. review 뒤 staged
diff가 바뀌면 관련 검증과 최종 diff review를 다시 수행한다. 필요하면 commit 후보만 담은 별도
worktree에서 검증한다.

### Commit 보류

필수 검증이나 review가 미충족이면 편집 완료와 별개로 commit을 보류한다. 완료 보고에 다음을 적는다.

- 보류 이유
- 완료된 편집과 검증
- staged/unstaged/untracked 경로
- 필요한 다음 조치 또는 authority

commit 보류를 구현·검증 미완료와 혼동하지 않는다.
## 실험 산출물

- 재현 설정, 선정된 기준 결과와 필요한 회귀 fixture만 명시적으로 commit한다.
- 반복 trace, 전체 원문 응답, 복제 snapshot, cache와 일회성 debug output은 자동 포함하지 않는다.
- 해당 evaluation/result 디렉터리에 README나 보존 정책이 있으면 이를 따른다.
- 정책 파일이 없으면 관련 component 계획이나 work item에 보존할 artifact와 제외할 artifact를 먼저
  명시한다.
- 이미 쌓인 미커밋 변경을 이 규칙을 근거로 일괄 commit, ignore 또는 삭제하지 않는다.
