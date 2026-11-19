# Docker Sandbox Backend Component

**Status:** `P7D_IMPLEMENTED_OFFLINE_REVIEWED__ACTUAL_NOT_MEASURED`

## 목적

기존 `SandboxBackendV1`을 실제 Docker container lifecycle에 연결한다. Planner는 executable, profile, network와
runtime event를 만들 수 없으며 Adapter는 실제 child hook으로 관찰한 event만 반환한다.

## 포함 범위

- BASELINE/PROOF마다 fresh container create/start-attached/wait/destroy
- exact image ID, host-registered program과 canonical input
- read-only rootfs, network none, non-root, capability/resource/time/output 제한
- attached stream의 single framed Adapter envelope와 target output/event channel 분리
- Python과 Node `CALLABLE_BYTES_V1` qualification Adapter
- fixed label orphan discovery와 fresh-process cleanup

## 제외 범위

- model-authored command/script, shell, arbitrary entrypoint와 image ENTRYPOINT 신뢰
- privileged/device/Docker socket/host bind/credential/port mount
- target stdout JSON을 runtime event로 직접 신뢰하는 방식
- 범용 instrumentation, arbitrary repository entry discovery와 language-specific verdict

## Core와 authority

Process-wide `DockerSandboxCoreV1`은 P7C `DockerDaemonAuthorityV1.command_port`, immutable program catalog,
verified daemon capability snapshot, live instance registry와 sticky dirty state를 소유한다. Raw runner, Docker
environment, lock, adoption record와 startup sweep을 다시 만들지 않는다.

P7D는 low-level `DockerSandboxProgramCommandV1`, authority의 one-time
`bind_sandbox_programs(records)`와 `command_port.create_sandbox(request)`를 추가한다. `Stage2DockerRuntimeV1`은
authority construction/startup sweep 직후, create 전 immutable `(executable_id, entrypoint, program_argv)` tuple을
exactly once bind한다. Bind 전 create는 argv 0회 `INVALID_CONFIG`다. Typed request의 executable ID를 exact lookup해
argv를 조립하고 Docker option에만 기존 control-flag 검사를 적용한다. Generic
`run(CONTAINER_CREATE, tail)`은 P7C inspector의 exact
`--name <safe> --label <fixed> --entrypoint /bin/true <image-id>` shape만 허용한다.

`Stage2DockerRuntimeV1`이 core/catalog를 한 번 만들고 `sandbox_core`를 노출한다. Active instance가 있거나 core가
dirty면 runtime close는 실패하고 authority/lock을 성공처럼 해제하지 않는다.

## Program과 candidate binding

`DockerAdapterProgramV1`은 `executable_id`, `language_id`, `CALLABLE_BYTES_V1`, fixed interpreter/parent/child
argv, minimum version, image source root, target module/callable, neutral/canary bytes, profile ID, frame version와
oracle observation recipe를 가진 frozen record다. Recipe의 source/sink/oracle value selector는 closed safe local
identifier이며 arbitrary expression이나 model-authored probe code가 아니다.

Initial Node catalog는 executable JavaScript와 `/usr/bin/node` 22.22.1 exact runtime만 지원하며 TypeScript는
별도 transpilation/pinned loader 계약 전까지 거부한다. Bootstrap이 target module load 전에 exact
version, stable global `WebSocket`과 필요한 Inspector protocol을 확인한다. Mismatch는 event 없는
`BACKEND_ERROR/ENVIRONMENT`이며 지원 version 확대는 새 host-executed qualification evidence를 요구한다.

`ProductAdapterRecordV1.executable_id`는 program lookup key이며 `ProductLoopFactoryV1.adapter_definition`은
immutable definition snapshot을 노출한다. Product service construction은 모든 record가 exactly one program에
resolve되고 language/root/profile/material 및 loop Adapter definition의 executable ID가 같으며 neutral material이
canary를 포함하지 않는지
pre-claim 검사한다. Docker engine에서는 injected core가 `docker_runtime.sandbox_core`와 같은 object여야 한다.

Candidate backend는 successful `VerifiedImageIntakeV1` 뒤에 만든다. Binding은 verified
`image_source_root`, source/sink evidence ID와 locator를 소유하며 두 evidence가 `matched_evidence_ids`에 있어야
한다. Locator join은 intake와 같은 `root / PurePosixPath(path)`이고 absolute path, `..`, NUL과 root escape를
거부한다. Executed root/path는 source binding과 exact 일치한다. Shared core에는 mutable candidate context를
저장하지 않는다.

## Adapter 실행과 관찰 의미

### Closed entry shape

`CALLABLE_BYTES_V1`은 catalog가 지정한 module의 fixed callable 하나를 case material bytes와 canonical
parameters로 호출한다. `SandboxCaseSpecV1.case_material`은 record의 exact neutral/canary bytes 중 case에 맞는
값이어야 한다. Adapter는 case label로 canary state를 만들지 않는다.

Python/Node parent는 target child를 만들고 target fd 1/2를 bounded capture, hook event를 fd 3으로 분리한다.
Parent만 stdout에 result frame 하나를 쓴다. Parent PID 1 종료는 container descendant를 함께 종료한다. Private
fd는 accidental target-output confusion을 막지만 malicious image에 대한 cryptographic integrity를 뜻하지 않는다.

Python V1은 target과 같은 process의 `sys.settrace`/fd 3을 사용하는 cooperative observer다. Target이 의도적으로
trace를 해제하거나 standard `os.write(3, ...)`로 fd 3에 canonical result를 쓰거나 native FFI로 observer를 우회하는 adversarial self-tampering은
이 component의 증명 범위 밖이다. Python qualification은 이 한계를 `COOPERATIVE_IN_PROCESS`로 기록하며 host
isolation이나 adversarial event integrity의 근거로 승격하지 않는다. Node V1은 parent-owned CDP observer이므로
`PARENT_CDP`로 기록한다.

### Arming과 seed

- Target invocation 전에 source/sink locator가 exact file/line hook에 resolve되어야 한다.
- Python은 pinned runtime의 `sys.settrace` line/call event로 normalized file와 line range를 관찰한다. V1 target은
  single-thread callable이며 function `co_lines()`가 locator range의 executable line을 하나 이상 포함해야 armed다.
  새 thread 생성은 `BACKEND_ERROR`다.
- Node parent는 target child를 random loopback `--inspect-brk`로 시작하고 pinned runtime의 built-in WebSocket으로
  external CDP session을 소유한다. Initial pause 뒤 fixed bootstrap checkpoint에서 invocation을 멈춘 채 locator별
  exact file URL의 function 경계를 포함한 range 전체 possible breakpoint를 조회·검증하고 physical breakpoint를 공유한다. Actual callable entry는
  `Debugger.setBreakpointOnFunctionCall`로 관찰한다. Recipe local은 top call frame `scopeChain`의 `local`, `block`,
  `catch`의 contiguous prefix를 first `local`까지만 lexical order로 조회해 exact identifier의 first own data binding만 읽는다. `closure`, `script`,
  `global`, `with` fallback과 accessor/getter는 거부한다. 모든 resolved
  location은 same script와 `[start_line, end_line]` 안이어야 하며 V8이 범위 밖으로 snap하면 unarmed다. Synchronous
  return 뒤 microtask/timer callback까지 event loop가 drain된 bootstrap-owned `beforeExit`에서 completion control frame을 쓰고,
  parent가 CDP를 detach한 후 같은 wall deadline 안에서 child exit를 확인한다. V1 Node callable은
  Promise/thenable을 반환하지 않는 synchronous ordinary non-arrow function으로 제한한다. Async/generator/arrow는
  invocation 전, Promise/arbitrary thenable은 completed result 전 거부한다. Python도 generator/coroutine과 target
  thread/process 생성을 거부한다. Supported `threading`/`_thread`/`os`/direct `posix`/`subprocess`와 private
  subprocess alias의 생성 entry point 및 observer rejection은 sticky failure로 기록해 target catch가 frame
  rejection을 지울 수 없다. Node도 worker/process denial을
  sticky failure로 유지하고 completion control 직전에 다시 검사한다. Target의 `beforeExit`/`exit` listener 등록은
  drain 뒤 작업을 숨길 수 있으므로 unsupported `BACKEND_ERROR`다.
- Result frame은 `source_probe_armed`, `sink_probe_armed`, oracle observer state를 담는다. Required source/sink와
  non-null oracle ID의 observer 미해결은 completed-zero-event가 아니라 `BACKEND_ERROR/ENVIRONMENT`다.
- `ENTRY`, `PROBE_HIT`, `SINK_CALL`, `ORACLE`은 fixed callable entry 이후 같은 child의 실제 hook hit에서만 발생
  순서대로 emit한다. Initial catalog는 `DISPATCH/GUARD_EFFECT`를 emit하지 않는다.
- `entry_rooted`는 entry hook 이후 같은 child trace에 속할 때만 true다.
- `ENTRY`는 actual callable material argument, `PROBE_HIT`은 source local, `SINK_CALL`은 sink local, `ORACLE`은
  oracle local을 관찰한다. ENTRY와 PROBE_HIT node는 source node, SINK_CALL은 sink node다.
- 각 seed는 관찰값에 exact canary가 있으면 `PRESENT`, 없으면 BASELINE에서 `ABSENT`, PROOF에서
  `NOT_APPLICABLE`이다. BASELINE canary는 frame 전체 `BACKEND_ERROR`다. Case label만으로 값을 만들지 않는다.
- Recipe local은 hook line 실행 전에 읽는다. Unbound/missing 또는 unsupported type은
  `ABSENT/NOT_APPLICABLE`가 아니라 frame 전체 `BACKEND_ERROR`다. Python `str`은 strict UTF-8 encode가
  성공해야 하며 lone surrogate는 unsupported다. Locator는 hook line 시작 시점에 local이 이미 bound된 위치여야 한다.
- `ORACLE`은 registered oracle hook hit와 admitted oracle ID가 일치할 때만 emit한다.

한 BASELINE/PROOF invocation에서 `ENTRY`, source, sink, oracle kind/node별 row는 최대 하나다. 첫 actual hit의
순서를 유지하되 후속 hit도 local type과 BASELINE canary를 검사하고, PROOF row는 후속 canary 관찰 시
`NOT_APPLICABLE`에서 `PRESENT`로 승격한다. Fixed Adapter event 상한은 네 개다. Node pause 처리에는 fixed cap을
두며 cap 초과는 `BACKEND_ERROR`, wall deadline은 `TIMEOUT`이다. Host는 `profile.event_limit`과 frame cap을 계속
검사한다.

## Private frame

Input/result는 각각 4-byte unsigned big-endian length와 ASCII-only, sorted-key canonical JSON 한 개다. Host는
declared/actual length, exact field set, duplicate key, UTF-8/ASCII, canonical re-encode, trailing bytes, output/event
cap을 검사한다.

Input은 version, case, candidate, canonical parameters, case material, route/probe/oracle IDs, verified root,
source/sink locator, `child_wall_ms=profile.wall_time_ms`와 `raw_output_bytes=profile.raw_output_bytes`를 가진다.
Result status는 `COMPLETED | TIMEOUT`이다.
`TIMEOUT`에는 target exit code와 event가
없다. `COMPLETED`에는 normalized exit code, base64 target stdout/stderr, arming state와 bounded seed rows가 있다.
Signal exit는 `128 + signal`이다. Result cap은 canonical envelope overhead, base64 expansion of
`2 * raw_output_bytes`, fixed per-event cap의 합으로 계산한다.

Target stdout/stderr의 JSON과 frame-like text는 event source가 아니다. Parent stderr는 bounded/redirected한다.

## Docker lifecycle와 profile

1. Host가 random canonical name을 정하고 exact image ID와 fixed OpenCheck label로 typed create한다.
2. Create는 `--pull=never`, `--interactive`, `--network=none`, `--read-only`, `--cap-drop=ALL`,
   `--security-opt=no-new-privileges=true`, pids/memory/swap/cpu, numeric uid:gid, bounded tmpfs,
   `--log-driver=none`, fixed `--workdir`와 `--entrypoint`, `--no-healthcheck`를 사용한다.
3. Image inspect에서 unsafe inherited Env의 non-empty 값과 declared `Volumes`를 거부한다. Image healthcheck는
   `--no-healthcheck`와 post-create disabled state로 덮어쓴다. Create는 `NODE_OPTIONS`,
   `PYTHONPATH`, `PYTHONHOME`, `LD_PRELOAD`, `LD_LIBRARY_PATH`를 defense-in-depth로 empty override한다. 이 때문에
   interpreter가 실행되지 않는 image는 `BACKEND_ERROR`인 unsupported environment다.
4. Create 뒤 inspect에서 exact image/name/label/entrypoint/cmd/workdir/env, `OpenStdin=true`, `Memory`,
   `MemorySwap`, `NanoCpus`, `PidsLimit`, `ReadonlyRootfs`, `CapDrop`, `SecurityOpt`, `NetworkMode`, `Tmpfs`, `User`,
   `LogConfig.Type`, `Privileged=false`, empty `Mounts/Binds/PortBindings/Devices`와 exact disabled healthcheck
   `Test=["NONE"]`를 확인한다. Scratch는
   `--tmpfs <path>:size=N,mode=1777`로 만들고 `HostConfig.Tmpfs`에서 exact 검증한다.
5. `start --attach --interactive`에 one input frame을 exact-length stdin으로 보내 one result frame을 읽는다.
6. Parent는 child wall 안에 target을 종료하고 TIMEOUT frame을 쓴다. Host attach deadline은 child wall + fixed
   transport margin이다. Wait/inspect/remove는 execution remainder가 아니라 각 fixed short timeout과 total cleanup
   budget을 사용한다. Cleanup verb 전 budget이 끝났으면 command 0회와 authority DIRTY다.
7. Valid result와 wait/inspect exit/OOM state를 교차검증하고 command port의 exact
   `container rm --force --volumes <id>`로 제거한다.

Daemon INFO의 `MemoryLimit`, `SwapLimit`, `PidsLimit`, `CpuCfsQuota`, exact `CgroupVersion="2"`와 host NCPU preflight 및
post-create exact inspect가 모두 필요하다. P7 profile은 `10 <= cpu_millis <= NCPU*1000`이다. Host path, port,
device, Docker socket과 target network는 허용하지 않는다.

Node parent는 spawn 직전 만든 하나의 absolute monotonic deadline을 inspector discovery/connect, 모든 CDP request,
pause queue drain, detach와 child exit에 사용한다. Valid control frame 전 child exit는 `BACKEND_ERROR`다. Control 뒤
live handle, pending request 또는 pause drain이 deadline을 넘으면 CDP force-close, child kill/reap 뒤 `TIMEOUT`
frame 하나만 쓴다.

## 오류와 cleanup

- daemon/version/profile/image config mismatch: create 전 `BACKEND_ERROR`
- valid Adapter timeout frame: reserved cleanup budget 안에서 remove 뒤 `TIMEOUT`
- inspect-confirmed OOM: remove 뒤 `RESOURCE_LIMIT`
- missing/malformed/duplicate/oversize frame, bootstrap nonzero, unresolved probe: `BACKEND_ERROR`
- valid frame의 out-of-scope, duplicate 또는 role/node-mismatched seed: private Adapter protocol
  `BACKEND_ERROR`; Execution Service로 전달하지 않음
- create nonzero/malformed ID: host-generated name으로 read-only inspect/list. Exact ID가 있으면 DIRTY 전에
  cleanup하고, absence/outcome을 증명할 수 없으면 authority DIRTY
- known failure와 exact ID: cleanup+absence 확인. Remove 실패는 authority/core/product DIRTY를 image lease release
  전에 latch
- attach timeout/cap 등 outcome-unknown mutation: authority DIRTY, same-process cleanup/lease mutation 금지, exact
  name/known ID를 recovery fact로 보존
- recovery: dirty process를 즉시 종료하고 fresh process의 fixed-label startup sweep만 사용하며 name/ID 확인은
  bounded, non-recursive exact-ID recovery로 제한

Valid-frame TIMEOUT과 confirmed RESOURCE_LIMIT이 cleanup된 경우만 instance removed state로 전환한다. Removed
instance의 later destroy는 clean no-op다. 이미 BLOCKED인 execution reason은 기존 precedence를 유지하고 cleanup
diagnostic은 dirty latch에 남는다.

## 테스트 시나리오

- authority-bound typed create만 fixed program argv의 `-c/-e`를 허용하고 generic create는 inspector shape만 허용
- program/product language/root/profile/material/executable closure와 foreign core construction 거부
- actual hook에서 sink 전 종료, sanitized PROOF `NOT_APPLICABLE`, BASELINE `ABSENT`, all-kind PRESENT, baseline
  canary와 unresolved probe를 구분
- Python/Node later PRESENT 승격, later BASELINE canary와 later unsupported local fail-closed; recursive ENTRY의 later
  argument도 동일하게 검증
- Python target이 observer/denial exception을 catch해도 sticky failure로 거부하며 `_thread` alias와
  `os.system`/`exec*`/`spawn*`/`fork*`/`subprocess.Popen` process path를 차단
- missing/unsupported cgroup version은 create 전 거부하고 exact cgroup v2만 지원
- Node missing frame local과 same-name closure/global canary가 `BACKEND_ERROR`로 끝남
- Node 22.22.1/required-feature preflight, sync callable와 async/generator/arrow/Promise/thenable reject
- pending CDP와 delayed child-exit deadline이 bounded TIMEOUT frame과 reap으로 끝남
- nested-function range와 deferred microtask/timer sink hit는 detach 전에 관찰하고 live handle은 deadline TIMEOUT
- target lifecycle listener와 deferred callback에서 catch한 denial은 completion 전 BACKEND_ERROR
- range 전체 actual-hit aggregation과 shared physical sink/oracle dispatch
- missing/unsupported local, out-of-range breakpoint와 non-null oracle unarmed는 `BACKEND_ERROR`
- target forged output, malformed/duplicate/noncanonical/oversize frame 거부
- exact HostConfig와 empty volume/mount/bind/port/device, unsafe env와 ENTRYPOINT override 검증
- create/start/wait/remove known failure, unknown mutation, child/attach deadline, reserved cleanup budget과
  fresh-process recovery
- 서로 다른 candidate facade가 shared core에서 locator/material을 섞지 않음
- hermetic fake runner가 temporary fixture root input을 root-agnostic exact bootstrap bytes에 전달하고 interpreter만
  `python→sys.executable`, `node→pinned /usr/bin/node`로 매핑해 Python/Node frame, fd 3과 actual hook을 검증
- opt-in dedicated Docker smoke에서 fresh two containers와 container/image orphan 0

## 완료 기준

- public Stage II/Stage I schema와 `SandboxCaseSpecV1`/`SandboxObservationV1`은 그대로다.
- Python host-executed bootstrap은 필수다. Pinned Node가 없으면 `NODE_BOOTSTRAP_NOT_MEASURED`이고 two-language
  완료를 주장하지 않는다.
- Offline 완료 상태는 `IMPLEMENTED_OFFLINE__ACTUAL_NOT_MEASURED`이며 actual daemon 실측 없이 qualification을
  올리지 않는다.
- Profile enforcement, cleanup ownership 또는 probe semantics를 실제/host-executed test로 증명하지 못하면
  activation은 `NOT_MEASURED` 또는 `HOLD`다.

## Amendment — 2026-10-11: P7D implementation-ready boundary

P7D는 P7C command port에 typed create boundary만 추가한다. Runtime event는 actual language hook과 armed-probe
proof에서만 생성하며 case label 기반 synthetic seed를 금지한다. Product catalog/program/core closure는 pre-claim,
candidate locator/source binding은 post-intake에 검사한다. Unknown mutation은 same-process recovery가 아니라 fresh
startup sweep으로 복구한다.

## Amendment — 2026-10-11: external Node observer와 first-hit evidence

Pinned Node에서 inspector Worker의 `Debugger.enable`이 완료되지 않는 구현 증거와 same-thread breakpoint에 대한 공식
제약을 반영해 Node observer를 fixed parent-owned external CDP로 바꾼다. Adapter evidence는 반복 횟수 대신 bounded
kind/node row를 보존하되, 후속 actual hit에서 관찰한 stronger canary state와 모든 fail-closed 위반을 반영한다.

## 공식 Docker 근거

- [container create](https://docs.docker.com/reference/cli/docker/container/create/)
- [container start](https://docs.docker.com/reference/cli/docker/container/start/)
- [container wait](https://docs.docker.com/reference/cli/docker/container/wait/)
- [container remove](https://docs.docker.com/reference/cli/docker/container/rm/)
