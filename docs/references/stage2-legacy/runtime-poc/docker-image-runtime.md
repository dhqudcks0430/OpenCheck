# Docker Image Runtime Component

## 책임

사용자가 제공한 Docker image archive를 host-owned reference로 받아 격리 engine에 import하고,
exact image ID와 기존 Stage I evidence를 결속한 뒤 bounded container를 실행한다.

## `DockerImageArchiveInputV1`

| Field | Type / bound | 규칙 |
| --- | --- | --- |
| `version` | literal `docker-image-archive-input-v1` | 필수 |
| `archive_ref` | opaque identifier ≤256 | Agent에 host path 비공개 |
| `archive_format` | `DOCKER_SAVE_TAR | OCI_ARCHIVE` | closed |
| `candidate_id` | identifier ≤128 | handoff와 일치 |
| `candidate_bundle_hash` | existing canonical hash | handoff 값 재사용 |
| `source_snapshot_hash` | existing canonical hash | handoff 값 재사용 |
| `requested_image_name` | text ≤256 or null | single entry의 archive name과 exact match하거나 null |
| `image_source_root` | absolute container path 1..256 | 사람 승인한 repository root |

registry URI, build context와 Dockerfile은 입력으로 받지 않는다.

## Import와 image identity

1. host가 upload size, archive 형식, tar traversal, device entry와 외부 reference를 검사한다.
2. import 전에 Docker save `manifest.json` config digest 또는 OCI `index.json`의 single manifest descriptor
   digest를 host가 계산한다.
3. 격리 engine에 import한다. archive tag는 manifest 내부 selection hint일 뿐 engine lookup에 쓰지 않는다.
4. v1은 image가 정확히 하나인 archive만 허용한다. `requested_image_name`이 있으면 그 entry의 exact
   archive name과 일치해야 한다.
5. sandbox profile은 dedicated engine image-store mode를 `CLASSIC | CONTAINERD`로 pin한다. v1 허용 pair는
   `DOCKER_SAVE_TAR + CLASSIC`과 `OCI_ARCHIVE + CONTAINERD`뿐이다. 전자는 config digest, 후자는 OCI
   `index.json`의 single image-manifest descriptor digest를 expected identity로 사용한다. nested index와
   cross pair는 거부한다.
   unknown mode도 거부한다.
6. engine inspection의 immutable `.Id`가 pinned mode의 expected identity와 일치해야 한다.
7. 이후 create/run은 tag가 아니라 exact image ID만 사용한다.

기본 image intake는 archive hash나 import receipt hash를 생성하지 않는다. Target qualification처럼 외부 archive
checksum이 이미 계약에 고정된 경우 resolver가 그 값 하나를 받아 import와 같은 held FD에서 검증할 수 있다. 별도
receipt hash나 파생 hash는 만들지 않으며 image ID는 engine/OCI가 제공한 identity다.

## Source-to-image binding

Host Image Inspector는 승인된 `image_source_root`와 repository-relative path를 결합하고, image를
실행하지 않은 채 engine copy/archive API 또는 OCI layer reader로 파일 bytes를 읽는다. 각
`SourceEvidenceBindingV1.excerpt_rule`에 따라 기존 producer 규칙으로 bytes를 만들고 existing
`content_hash`와 비교한다. P2에서는 `SourceEvidenceProvider`의 strict UTF-8, NUL 거부,
`str.splitlines()`와 trailing-newline 제거만 shared pure helper로 추출해 양쪽에서 사용한다. Inspector는
normalized absolute path의 resolved final entry가 exact one regular file인지 검증하고 symlink/device/directory
tar entry를 거부한다. user image 안의 interpreter나 Adapter가 binding 결과를 만들 수 없다.
계산값은 새 Stage II hash로 저장하지 않는다.

`SourceBindingV1`:

| Field | Type / bound | 규칙 |
| --- | --- | --- |
| `version` | literal `source-binding-v1` | 필수 |
| `candidate_id` | identifier ≤128 | 검사한 candidate |
| `image_id` | engine image ID ≤256 | 검사한 exact image |
| `image_source_root` | absolute container path ≤256 | 검사한 승인 root |
| `source_snapshot_hash` | existing canonical hash | 검사한 snapshot |
| `status` | `DECLARED | VERIFIED` | 전부 일치해야 `VERIFIED` |
| `eligible_evidence_ids` | sorted unique tuple 1..128 | verifiable binding 전체 |
| `checked_evidence_ids` | sorted unique tuple 0..128 | 실제 검사한 기존 ref |
| `matched_evidence_ids` | sorted unique tuple 0..128 | hash 일치 ref |
| `mismatched_evidence_ids` | sorted unique tuple 0..128 | mismatch/missing ref |

`checked = matched ∪ mismatched`, `matched ∩ mismatched = ∅`, checked는 eligible의 subset이다.
`VERIFIED`는 eligible이 non-empty이고 `checked = matched = eligible`, mismatch가 비었을 때만
허용한다. 빈 집합은 VERIFIED가 될 수 없다. P2의 `DECLARED` 결과는 source mismatch 진단용이며 image ref와
lease가 없으므로 P3 runtime admission에서 실행하지 않는다. `DECLARED` 탐색을 다시 허용하려면 P2 lease
계약과 final transition 제한을 함께 별도 amendment로 설계해야 한다.

## Sandbox profile

- candidate/attempt마다 ephemeral container
- rootless 또는 전용 격리 engine
- `network=none`, read-only rootfs, tmpfs scratch, capability drop, `no-new-privileges`
- non-root user, bounded CPU/memory/PID/wall time/output
- Docker socket, device, credential과 writable host path mount 금지
- exact image ID, candidate와 attempt label

v1 action은 generic `REQUEST`를 제공하지 않는다. Runner는 target entrypoint를 first-party Adapter
bootstrap으로 override하고 `create -i`와 attached stdin에 length-prefixed canonical input을 전달한다. Host bind와 writable
rootfs copy에 의존하지 않는다. Target network는 P7 전체에서 `none`이다. Event는 bootstrap이 만든 single
framed envelope에서만 읽고 exact `RuntimeEventV1`으로 revalidate한다. 이 증거의 의미는 “first-party
Adapter가 사용자 image 안에서 관찰함”이며 image보다 강한 독립 host/kernel 사실로 확대하지 않는다.

Runner는 같은 exact image ID/profile에서 `BASELINE`과 `PROOF`를 각각 새 container로 실행해 state를
격리하고 case별 result/event를 만든다. neutral/canary 값은 host가 만들며 model parameter가 아니다.

## Cleanup과 storage bound

- container는 성공·실패·timeout 모두 stop/remove하고 label sweep으로 잔여를 확인한다.
- imported image는 exact image ID별 run lease/reference count를 가진다.
- archive tag는 dedicated engine namespace 안에만 두고 selection/실행에 사용하지 않는다. tag만
  `rmi`해 image를 우발적으로 삭제하지 않는다.
- 마지막 lease가 끝나면 image를 제거한다. 동시 run이 있으면 제거를 보류한다.
- logical engine image/storage quota는 serialized import 전후에 검사한다. physical filesystem quota는 P7
  실제 adapter activation 조건이다.
- cleanup 실패는 성공으로 축소하지 않고 typed cleanup block으로 남긴다.
- process 시작 시 authority root에 이미 adopted된 single-owner dedicated engine의 모든 image를 sweep해 crash 뒤
  orphan lease를 정리한다. Unadopted engine은 empty 확인 전 삭제하지 않는다.
  P2 fake registry는 lease 전 startup을 지연 수행할 수 있다. P7C actual authority는 service construction에서
  startup을 한 번 수행하며 실패 뒤 same-process retry하지 않는다. Runtime cleanup 실패는 registry를 terminal
  dirty로 만들고 process restart 전 새 import를 막는다.

## 완료 기준

- fake engine이 import, inspect, source verify, create, baseline/proof, collect, cleanup 순서를 재현한다.
- exact image ID와 verified source binding이 candidate/approval/attempt에 결속된다.
- default test는 Docker daemon·Docker binary·network를 사용하지 않는다. P7C runner 자체의 timeout,
  stream cap과 process-group 종료는 `sys.executable -I -c` hermetic child로 검증할 수 있다.

## P2 구현 상태

`image_runtime.py`는 host port와 bounded policy, `image_archive.py`는 Docker save/OCI preflight,
`image_intake.py`는 exact import/source binding/lease lifecycle을 소유한다. P2는 deterministic fake engine과
in-memory archive resolver로 구현됐으며 실제 Docker daemon adapter, container 실행과 network는 없다.
Stage I source provider와 P2는 `stage_i/evidence/source_excerpt.py`의 decode/splitlines helper를 공유한다.
Stage II focused test 98개와 Stage I 관련 회귀 52개가 통과했고 Sonnet 5.5 medium 최종 review는
`APPROVE C0/H0/M0/L2/I1`이다.

## Amendment — 2026-10-10: P2 intake 구현 경계

P2는 image를 실행하지 않는다. host-owned `ArchiveResolverV1`이 opaque reference를 seekable binary
handle로 바꾸고, uncompressed tar parser가 native format/mode pair의 single-image archive를 검증한 뒤
expected identity를 계산한다. `ContainerEngineV1`에는 tag lookup이 없으며 stream import, exact-ID
inspect/remove와 managed-image listing만 둔다. 실제 Docker adapter는 P7 activation 전까지 구현하지 않는다.

Docker save/classic은 config digest, OCI/containerd는 OCI index의 single image-manifest descriptor digest를
expected identity로 쓴다. nested index와 cross pair는 거부한다. Dedicated engine은 한 host process의 한
registry만 소유하며 registry가 engine과 inspector를 직접 결속한다. 하나의 lock이 startup sweep, intake와
release를 직렬화한다. Import outcome은 exactly one expected ID여야 하고 lock 안에서 cleanup-set ref를 잡은
뒤 validation한다. cleanup은 refcount가 0인 ID만 제거하며 runtime 실패는 registry를 terminal dirty로 만든다.
persistent crash journal, physical filesystem quota와 container sweep은 후속 phase다.

P7 real adapter는 leased ID를 archive tag/ref name과 독립적으로 retain해 engine GC 대상이 되지 않게 해야
한다. dual-metadata Docker save/OCI archive smoke로 native metadata consumer와 exact ID reporting을 검증한다.

Source binding은 image 실행 없이 `ImageFileInspectorV1`로 regular/non-symlink bytes를 읽는다. P1의 complete,
non-truncated `SNIPPET_LINES` 전체를 Stage I과 공유하는 pure excerpt helper로 재생성해 기존
`content_hash`와 비교한다. mismatch/missing/unsupported source는 checked+mismatched `DECLARED`로 남고,
모든 eligible evidence가 일치할 때만 `VERIFIED`다. `DECLARED`는 imported image ref를 즉시 release하고
lease 없이 반환하며 `VERIFIED`만 lease를 넘긴다. 새 archive/import/source hash는 추가하지 않는다.

P7에서는 dedicated engine store의 cross-process exclusive ownership과 physical filesystem quota를 activation
gate로 확인한다. P3의 live-lease 검사는 host wiring guard이므로 P7은 registry ownership query까지 확인한다.

## Amendment — 2026-10-11: P7 Docker image adapter

P7C는 기존 `ArchiveResolverV1`, `ContainerEngineV1`, `ImageFileInspectorV1`와
`ImageLeaseRegistryV1` orchestration을 유지한다. 첫 activation은 `DOCKER_SAVE_TAR + CLASSIC`만
지원한다. Shared Docker Desktop, rootful daemon, OCI/containerd fallback, registry pull/build, image label
mutation과 새 hash/receipt는 범위 밖이다.

### Authority와 rootless daemon profile

Product composition은 private `authority_root`에 `RuntimeLockV1` 한 개를 획득하고 그 exact object를 P7B
approval authority와 P7C `DockerDaemonAuthorityV1`에 공유한다. Docker authority는 held lock과 같은
canonical root를 확인한다. Lock 획득 전에는 `info`를 포함한 Docker argv를 실행하지 않으며 startup,
intake, inspection, cleanup과 exit empty-store 확인이 끝날 때까지 lock을 유지한다. 다른 root의 lock,
닫힌 lock 또는 두 번째 process는 Docker argv 0회로 거부한다.

Daemon identity와 lock root는 1:1이다. Socket은 symlink 없는
`<authority_root>/docker-run/docker.sock`, `DockerRootDir`은 symlink 없는
`<authority_root>/docker-data`, adoption record는
`<authority_root>/docker-daemon-adoption-v1.json` exact path만 허용한다. Preflight는 이 canonical path equality를
delete argv 전에 검증한다. 따라서 서로 다른 authority root가 같은 daemon/store를 adopt할 수 없다.

V1은 OpenCheck euid가 실행하는 전용 rootless classic/overlay2 dockerd만 허용한다. Host config는 root/euid
owner이고 group/world-writable이 아닌 absolute Docker CLI와 그 exact CLI version, explicit Unix socket,
expected daemon ID, `DockerRootDir`, server version과 physical cap을 pin한다. Socket
parent는 symlink 없는 euid-owned `0700`, socket은 euid-owned `0600` 또는 euid primary-gid `0660`이다.
Root dir은 symlink 없는 euid-owned `0700|0710`이다. Private config environment에서
`docker info --format '{{json .}}'`의 daemon ID, root dir, driver, DriverStatus, server version,
`name=rootless` security option을 exact 검증한다. Driver가 `overlay2`이고 DriverStatus에
`driver-type io.containerd.snapshotter.v1`가 없어야 한다. Docker Desktop marker, rootful, default/remote
context, unknown store는 deletion 전에 HOLD다.

CLI file의 모든 ancestor directory는 non-symlink, root 또는 euid owner이고 group/world-writable이 아니어야
한다. Version pin은 daemon/CLI 호환성 경계이며 filesystem trust를 대신하지 않는다.

모든 CLI call은 private euid-owned `HOME/DOCKER_CONFIG`와 fixed `PATH`,
`DOCKER_HOST=unix://<pinned socket>`만 포함한 environment를 사용한다. Inherited `DOCKER_HOST`,
`DOCKER_CONTEXT`, config와 plugin/hook state를 전달하지 않고 `--context`를 금지한다.

### Adoption과 deletion authority

Adoption record는 strict canonical JSON
`{version:"docker-daemon-adoption-v1", daemon_id, docker_root_dir, socket_path, driver, server_version}`이며
새 hash를 저장하지 않는다. Held lock 아래 private temp를 `O_CREAT|O_EXCL|O_NOFOLLOW|O_CLOEXEC`, mode
`0600`으로 쓰고 file fsync, no-replace link/rename, directory fsync 순으로 publish한다. Record read는
regular/euid-owned/`0600`/nlink 1/size cap과 exact schema를 검증한다. Missing record와 truly empty store만
최초 adopt할 수 있다. Partial/corrupt/mismatched record, stray temp 또는 missing record+non-empty store는
HOLD이며 delete argv는 0회다. Recovery는 operator가 data root와 record를 명시적으로 초기화하는 방식이다.

Empty store는 `image ls -a --no-trunc`, `container ls -a`, `volume ls`가 모두 0인 상태다. Adopted
startup은 fixed OpenCheck label container를 먼저 `rm --force --volumes`로 제거한다. Unlabeled container가
남으면 image deletion 없이 HOLD한다. 그 뒤 all-image exact ID sweep, dangling anonymous-volume sweep을
수행하고 empty를 재확인한다. Inspection을 포함한 모든 product container는 fixed label을 쓰며 removal은
volume을 함께 제거한다. Prune과 tag-only `rmi`는 금지한다.

### Bounded Docker CLI runner

Raw subprocess runner는 `DockerDaemonAuthorityV1`이 private하게 생성·소유하며 직접 export하지 않는다.
P7C engine/inspector와 P7D core는 authority-bound command port만 받는다. 각 call은 held lock object와 canonical
root identity, authority open 상태를 다시 확인한다. Lock close 뒤에는 모든 argv가 0회이며 authority DIRTY 뒤에는
mutating argv가 0회다. Verb는 `INFO | VERSION | IMAGE_LIST | IMAGE_INSPECT | IMAGE_LOAD | IMAGE_REMOVE |
CONTAINER_LIST | CONTAINER_CREATE | CONTAINER_START_ATTACH | CONTAINER_WAIT | CONTAINER_INSPECT |
CONTAINER_COPY | CONTAINER_REMOVE | VOLUME_LIST | VOLUME_REMOVE` closed set이다.

| Class | Verb |
| --- | --- |
| read | `INFO`, `VERSION`, `IMAGE_LIST`, `IMAGE_INSPECT`, `CONTAINER_LIST`, `CONTAINER_INSPECT`, `CONTAINER_COPY`, `VOLUME_LIST` |
| mutating | `IMAGE_LOAD`, `CONTAINER_CREATE`, `CONTAINER_START_ATTACH` |
| cleanup | `CONTAINER_WAIT`, `CONTAINER_REMOVE`, `IMAGE_REMOVE`, `VOLUME_REMOVE` |

DIRTY 뒤에는 read만 허용하고 mutating/cleanup은 다음 process의 fresh startup sweep으로 넘긴다. Command port는
`argv_tail`에서 context/host/config/TLS/input을 바꾸는 long/short flag, 대응 `--flag=value`와 모든 `prune`
command를 거부한다.

Private runner의 `run(verb, argv_tail, *, stdin, stdout, stderr_cap, timeout_s)`는 pinned absolute binary와
argv list, `shell=False`, `start_new_session=True`만 사용한다. `stdin`은
`None | bytes | (reader, exact_len)`, `stdout`은 `Capture(cap) | Stream(consumer, raw_cap)`이다.
Reader stdin은 writer thread로 exact length를 보내고 다음 read가 EOF인지 검사하며 stdout/stderr를 동시에
drain한다. `image load`는 stdin만 사용하고 `--input <path>`를 금지한다.

Timeout, cap 초과 또는 runner 내부 `BaseException`은 group leader를 drain/pump 종료 전 reap하지 않고 process
group `SIGKILL`, bounded reap 뒤 typed
failure를 낸다. `info/ls/inspect`는 짧은 고정 timeout, load/cp는 archive/source cap에 비례한 bounded
timeout을 사용한다. `image load`, `container create/rm`, `image rm`, `volume rm`에서 timeout/kill이
발생하면 daemon-side 결과가 불명확하므로 authority와 registry를 DIRTY로 만들고 같은 process에서 retry하지
않는다. Recovery는 다음 process의 adopted startup sweep이다.

Default tests는 Docker binary와 network를 사용하지 않는다. Runner의 stdin pump, simultaneous drain, cap,
timeout과 killpg는 hermetic `sys.executable -I -c` child로 검증할 수 있다. Adapter/authority/inspector는
argv, environment와 stdin length를 기록하는 injected fake runner를 쓴다.

### Descriptor-owned archive와 import

`archive_ref`는 `[A-Za-z0-9._-]{1,128}` single component이며 `.`과 `..`는 금지한다. Resolver root는
symlink 없는 euid-owned `0700` directory다. Root dirfd에서
`openat(O_RDONLY|O_NOFOLLOW|O_NONBLOCK|O_CLOEXEC|O_NOCTTY)`하고 `fstat`으로 regular/euid-owned/
`0400|0600`/nlink 1/`0 < size <= max_archive_bytes`를 확인한다. Identity는 held fd의
`(st_dev, st_ino, st_size, st_mtime_ns, st_ctime_ns)`이며 preflight와 import 뒤 exact recheck한다. Import
pump도 held fd에서 exact `size_bytes`만 읽는다. Optional external checksum policy가 있으면 resolver가 metadata 검사 뒤
같은 held FD를 한 번 hash하고 identity를 재검사한 다음 offset 0으로 되돌려 import에 넘긴다.

Activation은 `DockerRootDir`이 parent와 다른 dedicated filesystem이고
`statvfs(root).f_blocks * f_frsize <= configured physical cap`임을 증명해야 한다. Project quota verification은
V1에서 지원하지 않으며 dedicated filesystem이 아니면 HOLD/NOT_MEASURED다. Import 전
`statvfs(root).f_bavail * f_frsize >= 2 * archive_size + reserve`를 요구한다.

Engine은 매 intake 시작에 daemon ID/root/driver/store mode를 다시 검증한다. Import identity는
`docker image load -q` text/tag가 아니라 전후 `image ls -a --no-trunc`의 deduplicated exact ID set
difference다. Import 직전 store는 empty여야 하며 pre-existing expected ID도 HOLD/DIRTY다. P7C engine은
`LocalResolvedArchiveV1` exact instance만 받아 held fd의 `size_bytes`로 runner exact-length stdin을 구성하고
arbitrary `BinaryIO` EOF import를 거부한다. `storage_usage_bytes()`는 formatted `image inspect`의 single JSON object에서
listed ID별 `.Size` 정수를 읽고
합이다. Preflight expected
config digest와 immutable inspect `.Id`가 exact 일치해야 한다. Last lease는 exact ID
`image rm --force`로 untagged/multi-tag image를 한 번 제거하고 empty store를 확인한다. Classic store에는
automatic image GC가 없다는 전제에서 leased ID를 exact retain한다.

### Non-running source inspector

Inspector는 exact image ID, fixed label과 `--entrypoint /bin/true`로 non-running container를 만들고
`docker cp <container>:<absolute-path> -` stdout을
`max_source_file_bytes + 64 KiB header allowance` raw-byte-capped stream으로 읽는다. Tar stream mode에서
local PAX와 GNU long-name header는 허용하고 global PAX는 거부한다. 정확히 basename 하나의
`REGTYPE|AREGTYPE` member와 zero trailer만 허용하며 declared/actual bytes가 같은 cap 이하여야 한다.
Second member 또는 non-zero trailer는 `NOT_REGULAR`이다.

Final member symlink는 `SYMLINK`, directory/hardlink/device/FIFO는 `NOT_REGULAR`이다. Header-declared source
size 또는 streamed source bytes가 `max_source_file_bytes`를 넘으면 consumer가 process를 중단하더라도 cleanup
성공 뒤 `TOO_LARGE`다. Runner timeout, raw-stream/stderr cap과 runner-initiated transport kill은
`UNAVAILABLE`이다. Exit-0 truncated stream, declared/actual size mismatch, global PAX와 그 밖의 malformed tar는
cleanup 성공 뒤 `NOT_REGULAR`이다. `docker cp`가 정상 launch 뒤 nonzero로 끝났더라도 exact daemon identity와
inspection container가 응답하고 follow-up `rm --force --volumes`가 성공하면 user-image path mismatch인
`NOT_REGULAR`로 분류한다. Stderr 문구는 authority가 아니다. CLI launch/connection,
daemon identity, create 또는 removal failure만 `UNAVAILABLE`이다. Missing/unsupported/oversize는 ordinary
source mismatch인 `DECLARED`로 남고 registry를 DIRTY로 만들지 않는다. Infrastructure failure만 fail closed하여
cleanup을 먼저 시도한 뒤 registry를 DIRTY로 만든다. Intermediate path
symlink를 별도로 거부하지 않는 완화는 기존 inventory content hash 결속 때문에 유지한다.

### Lifecycle, cleanup과 handoff

Daemon authority가 service construction에서 container→image→volume sweep 전체를 소유한다. 그 뒤 registry
public `startup()`은 image listing 0을 확인하고 `READY`로 전환한다. 어느 단계든 실패하면 construction failure
또는 registry DIRTY latch이며 same-process retry와 request claim은 없다. Product는 authority/registry가 open+READY가 아니면
claim 전에 `RUNTIME_BLOCKED`를 반환한다. `DockerDaemonAuthorityV1.close()`는 registry lock 아래 새 intake를
먼저 fence하고 active lease 0을 확인한 뒤 image/container/volume empty를 검사한다. Close가 Docker authority
lock을 가진 채 registry를 기다리는 경로는 없다. Product owner는 Docker authority close가 성공한 뒤 P7B
approval authority와 shared lock을 닫는다. Failure는 DIRTY/HOLD recovery fact로 남긴다.

P7C가 authority-bound command port, `DockerDaemonAuthorityV1`, fixed label과 verified daemon/resource facts를
export한다. P7D `DockerSandboxCore`는 이를 주입받아 사용하며 raw runner, 별도 CLI, lock 또는 startup sweep을 만들지
않는다. P7E의 recorded-container recovery는 같은 fixed-label sweep을 검증한다.

필수 offline matrix는 lock/root mismatch, adoption corruption/no-delete, labeled/unlabeled container와
`VOLUME`, resolver symlink/FIFO/hardlink/mode/TOCTOU, runner stdin/cap/timeout, untagged/multi-tag/
dual-metadata import, tar member/status mapping, removal failure와 DIRTY latch를 포함한다. Actual smoke는 explicit
opt-in dedicated daemon에서 import→source verify→lease release 뒤 image/container/volume orphan 0을 검사한다.
Daemon이 없으면 `IMPLEMENTED_OFFLINE__ACTUAL_NOT_MEASURED`이고 P7D offline 구현은 진행할 수 있다.

Known limitation: daemon/container가 응답하고 cleanup이 성공한 transient image filesystem read failure도
`NOT_REGULAR`로 축소되어 `DECLARED`/`SOURCE_BINDING_UNVERIFIED`로 저장될 수 있다. 실행 가능 상태로 올라가지는
않지만 같은 claim을 자동 retry하지 않는다. Server/CLI upgrade는 adoption mismatch이므로 store가 empty인
상태에서 operator가 data root와 adoption record를 명시적으로 재초기화해야 한다.

공식 동작 근거는 [image load](https://docs.docker.com/reference/cli/docker/image/load/),
[image inspect](https://docs.docker.com/reference/cli/docker/image/inspect/),
[container copy](https://docs.docker.com/reference/cli/docker/container/cp/)와
[Engine API](https://docs.docker.com/reference/api/engine/)다.

## Amendment — 2026-10-11: P7D typed container create

P7C의 generic `CONTAINER_CREATE` validator는 `-c`를 거부하지만 `-e`와 arbitrary post-image argv를 완전히
닫지 못한다. P7D는 low-level `DockerSandboxProgramCommandV1`, authority의 one-time
`bind_sandbox_programs(records)`와 `DockerAuthorityCommandPortV1.create_sandbox()`를 추가한다.
`Stage2DockerRuntimeV1`은 authority construction/startup sweep 직후, sandbox create를 노출하기 전에 immutable
`(executable_id, entrypoint, program_argv)`를 exactly once bind한다. Bind 전 create는 argv 0회
`INVALID_CONFIG`다. Authority는 typed request의 executable ID를 lookup해 argv를 조립한다. Generic create는 P7C inspector의 exact
`--name <safe> --label <fixed> --entrypoint /bin/true <image-id>` shape만 허용한다.

Typed create도 기존 authority의 held-lock/open/non-DIRTY 검사와 unknown-mutation DIRTY 규칙을 그대로 따른다.
Create nonzero 또는 malformed ID는 host-generated name을 read-only inspect/list해 exact outcome을 분류한다. Known
container는 DIRTY latch 전에 exact remove하고 absence를 확인한다. Outcome이 불명확하면 같은 process에서 cleanup을
추측하지 않고 authority/registry를 DIRTY로 만들어 fresh startup sweep으로 넘긴다.
