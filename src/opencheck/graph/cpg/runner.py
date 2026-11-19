"""Joern execution in isolated subprocesses (spec §5 data flow, §7, §8.1).

``joern-parse`` only parses (it never executes target code). Each module's inventory files are copied
into a fresh private directory so Joern sees exactly the planned files (no symlinks, no siblings).
Processes run in their own session with a hard timeout (process-group kill), ``stdin`` closed and a
minimal environment, always inside a private network namespace (``unshare --net``). **Fail-closed:** when
network isolation cannot be guaranteed the executor reports Joern as unavailable and refuses to run it
(§7 "네트워크 없는 샌드박스"); there is no unisolated mode. Resource caps (decision lock §3): stdout is
bounded (``max_output_bytes``), stderr keeps a bounded tail, and ``limits.max_memory_mb`` is a
**resource-exhaustion guard** (target code is never executed, so it is not a security boundary). It is
applied as ``ulimit -d`` (RLIMIT_DATA — RLIMIT_AS cannot be used: the JVM reserves far more address space
than it commits and does not start even at 4 GiB) and decided on the **whole process tree**, never on one
process: a breached cap kills the process group and is reported as ``limit_exceeded`` (the module build
then fails closed).

Memory gates (all must hold for the run to be adopted; any breach => ``limit_exceeded="max_memory_mb"``):

1. **Tree-aggregate RSS watchdog** (always): every :data:`_RSS_POLL_S` the supervisor sums the *concurrent*
   resident memory of every live process in the tree (process group ∪ ``ppid`` descendants of the measuring
   parent, ``/proc/<pid>/statm``) and tracks the peak aggregate. ``ru_maxrss`` is per-process — two
   children of 53 MiB each report 53 even though the tree held 106 — so it is never the tree measure.
   Shared pages are counted once per process (conservative). A spike shorter than the polling interval
   can still be missed; gate 3 closes that gap where the host allows it.
2. **Per-process kernel high-water mark** (always, lower bound): a tiny measuring parent
   (:data:`_PEAK_WRAPPER`) reaps the target with ``wait4`` and reports its ``ru_maxrss`` (target and reaped
   descendants, each individually) on a private pipe. It catches a single process that exceeds the cap and
   exits between two polls. Read there and not here because a child forked from a large parent inherits
   the parent's RSS as its high-water mark; the measuring parent is a small isolated interpreter. A report
   that cannot be read for a process that was not already killed fails closed.
3. **cgroup v2 hard cap** (when :func:`_memory_cgroup_runner` finds a delegated subtree — a systemd user
   manager — at executor start): the measuring parent runs in a transient scope with
   ``memory.max = cap`` and ``memory.swap.max = 0``, so the kernel itself bounds the tree without a sampling
   gap, and reports the scope's ``memory.peak`` and ``memory.events`` ``oom_kill`` before exiting. An OOM kill
   in the scope, a peak above the cap, or an unreadable report fails closed. Without delegation (e.g. a
   process outside any delegated subtree) gates 1 and 2 decide alone; telemetry says which applied
   (``cgroup_memory_max_mb`` = cap or ``None``).

Wall time and peak RSS are telemetry only (never projection identity). ``None`` = NOT_MEASURED.
"""
from __future__ import annotations

import os
import re
import shutil
import signal
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from opencheck.graph.cpg.errors import CpgSubstrateError
from opencheck.graph.cpg.queries import (
    FLOW_DONE,
    STRUCTURE_DONE,
    flow_query,
    structure_query,
)
from opencheck.threat_models import CompiledQueryV1, ResolvedPolicyV1

FRONTEND_LANGUAGE_FLAG = {"pysrc2cpg": "PYTHONSRC", "jssrc2cpg": "JSSRC", "javasrc2cpg": "JAVASRC"}
_JAR_VERSION = re.compile(r"^io\.joern\.([a-z0-9-]+)-([0-9][0-9A-Za-z.+_-]{0,62})\.jar$")
DEFAULT_MAX_OUTPUT_BYTES = 256 * 1024 * 1024   # >= max_calls/max_flows x record size (§4.1 U2 provisional)
STDERR_TAIL_BYTES = 4096
_RSS_POLL_S = 0.05                              # tree-aggregate RSS sampling interval (gate 1)
_ULIMIT_FAILED = 125                            # exit status when the shell could not apply the rlimit
_PEAK_REPORT_MAX = 96                           # bytes: one report line from the measuring parent
_NUM = rb"(0|[1-9][0-9]{0,18})"
_PEAK_LINE = re.compile(_NUM + rb" (-|" + _NUM[1:-1] + rb") (-|" + _NUM[1:-1] + rb")\n")
_SCOPE_ENV_KEYS = ("XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS")   # reach the user manager; never the target
_SCOPE_SET_KEYS = ("INVOCATION_ID",)            # set by systemd for the scope; never the target

# Measuring parent: this interpreter (``/proc/self/exe -I -S -c``, stdlib ``os``/``sys`` only); argv: report
# fd, mode (``cgroup`` | ``-``), comma-separated environment keys to drop before exec, target argv... It forks
# the target, reaps it and writes ``"<ru_maxrss KiB> <memory.peak KiB|-> <oom_kill|->"`` to the report fd
# (cgroup fields only in ``cgroup`` mode, read from its own scope while that scope is still alive), then exits
# with the target's status (128+signal when the target was killed by a signal). The target never holds the
# report fd.
_PEAK_WRAPPER = (
    "import os, sys\n"
    "fd = int(sys.argv[1])\n"
    "for key in filter(None, sys.argv[3].split(',')):\n"
    "    os.environ.pop(key, None)\n"
    "pid = os.fork()\n"
    "if pid == 0:\n"
    "    try:\n"
    "        os.close(fd)\n"
    "        os.execvp(sys.argv[4], sys.argv[4:])\n"
    "    finally:\n"
    "        os._exit(127)\n"
    "_, status, usage = os.wait4(pid, 0)\n"
    "peak = oom = b'-'\n"
    "if sys.argv[2] == 'cgroup':\n"
    "    try:\n"
    "        with open('/proc/self/cgroup', 'rb') as h:\n"
    "            rel = h.read().split(b'\\n')[0]\n"
    "        if rel.startswith(b'0::/'):\n"
    "            base = b'/sys/fs/cgroup' + rel[3:]\n"
    "            with open(base + b'/memory.peak', 'rb') as h:\n"
    "                kib = int(h.read()) // 1024\n"
    "            with open(base + b'/memory.events', 'rb') as h:\n"
    "                events = dict(line.split() for line in h.read().splitlines())\n"
    "            peak, oom = b'%d' % kib, b'%d' % int(events[b'oom_kill'])\n"
    "    except (OSError, ValueError, KeyError):\n"
    "        peak = oom = b'-'\n"
    "os.write(fd, b'%d %s %s\\n' % (usage.ru_maxrss, peak, oom))\n"
    "code = os.waitstatus_to_exitcode(status)\n"
    "os._exit(code if code >= 0 else 128 - code)\n"
)

# Probe run under the candidate scope: prints the scope's ``memory.max`` and ``memory.swap.max``.
_CGROUP_PROBE = (
    "base = '/sys/fs/cgroup' + open('/proc/self/cgroup').read().split('\\n')[0][3:]\n"
    "print(open(base + '/memory.max').read().strip(), open(base + '/memory.swap.max').read().strip())\n"
)
_CGROUP_PROBE_MB = 64


@dataclass(frozen=True)
class _PeakReport:
    ru_maxrss_kib: int                  # per-process kernel high-water mark (gate 2)
    cgroup_peak_kib: int | None         # scope memory.peak (gate 3); None outside cgroup mode / unreadable
    cgroup_oom_kills: int | None        # scope memory.events oom_kill; None outside cgroup mode / unreadable


@dataclass(frozen=True)
class ProcessResult:
    returncode: int | None              # None when the process was killed or breached a cap (timeout or limit)
    stdout: str
    stderr_tail: str
    timed_out: bool
    wall_ms: int
    peak_rss_mb: int | None
    limit_exceeded: str | None = None   # "max_memory_mb" | "max_output_bytes" when a cap was breached


class CpgExecutor(Protocol):
    """Injectable Joern boundary (offline tests use a fake)."""

    joern_version: str | None          # None => Joern unavailable / version mismatch / sandbox refused
    network_isolated: bool             # False => the pipeline must not run Joern (fail-closed)

    def frontend_version(self, frontend: str) -> str | None: ...

    def parse(self, frontend: str, input_dir: Path, out_cpg: Path, timeout_s: int, *,
              max_memory_mb: int | None) -> ProcessResult: ...

    def query(self, script: str, workdir: Path, timeout_s: int, *, max_memory_mb: int | None) -> ProcessResult: ...

    def host_limits(self, max_memory_mb: int | None) -> dict[str, int | None]: ...


def _tree_rss_kib(root: int) -> int:
    """Concurrent resident memory (KiB) of the process tree of ``root`` (Linux ``/proc``).

    Members: ``root``, every live process in process group ``root`` and every ``ppid`` descendant of
    ``root`` (also one that left the group). Each member's current RSS (``statm`` resident) is summed, so
    simultaneous children add up — unlike ``ru_maxrss``, which is per process.
    """
    page_kib = os.sysconf("SC_PAGE_SIZE") // 1024
    children: dict[int, list[int]] = {}
    members = {root}
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        try:
            with open(f"/proc/{entry}/stat", "rb") as handle:
                fields = handle.read().rsplit(b")", 1)[1].split()  # after "(comm)": state, ppid, pgrp, ...
            pid, ppid, pgrp = int(entry), int(fields[1]), int(fields[2])
        except (OSError, IndexError, ValueError):
            continue  # process exited while scanning
        children.setdefault(ppid, []).append(pid)
        if pgrp == root:
            members.add(pid)
    tree: set[int] = set()
    frontier = list(members)                       # the group and everything descending from it
    while frontier:
        pid = frontier.pop()
        if pid not in tree:
            tree.add(pid)
            frontier.extend(children.get(pid, ()))
    total = 0
    for pid in tree:
        try:
            with open(f"/proc/{pid}/statm", "rb") as handle:
                total += int(handle.read().split()[1])
        except (OSError, IndexError, ValueError):
            continue  # exited: no longer concurrent
    return total * page_kib


def _with_memory_limit(argv: list[str], max_memory_mb: int | None) -> list[str]:
    """``ulimit -d`` (RLIMIT_DATA, soft = hard, inherited by the JVM). Failure to apply => no exec."""
    if max_memory_mb is None:
        return argv
    script = f'ulimit -c 0 && ulimit -d {max_memory_mb * 1024} || exit {_ULIMIT_FAILED}; exec "$@"'
    return ["/bin/sh", "-c", script, "oc-cpg-limit", *argv]


def _read_peak_report(read_fd: int) -> _PeakReport | None:
    """The measuring parent's report line, else ``None`` (killed before reporting / malformed)."""
    data = b""
    while len(data) <= _PEAK_REPORT_MAX:
        block = os.read(read_fd, _PEAK_REPORT_MAX + 1)
        if not block:
            break
        data += block
    match = _PEAK_LINE.fullmatch(data)
    if match is None:
        return None
    rss, peak, oom = match.groups()
    return _PeakReport(int(rss), None if peak == b"-" else int(peak), None if oom == b"-" else int(oom))


def _memory_breached(report: _PeakReport | None, max_memory_mb: int, cgroup: bool) -> bool:
    """Post-exit gates 2 and 3 (gate 1 kills during the run). Anything unreadable cannot show the cap held."""
    cap_kib = max_memory_mb * 1024
    if report is None or report.ru_maxrss_kib > cap_kib:
        return True
    if cgroup:
        return (report.cgroup_peak_kib is None or report.cgroup_oom_kills is None
                or report.cgroup_oom_kills > 0 or report.cgroup_peak_kib > cap_kib)
    return False


def _memory_cgroup_runner() -> str | None:
    """``systemd-run`` when a transient user scope really gets ``memory.max``/``memory.swap.max``, else ``None``.

    Runtime probe (environment-dependent, never required): the user manager owns a delegated cgroup v2
    subtree, so it can place a process under a hard memory cap even where this process cannot create or
    enter a cgroup itself. Anything else (no user manager, no delegation, no memory controller) => ``None``
    and the tree-aggregate watchdog decides alone.
    """
    systemd_run = shutil.which("systemd-run")
    if systemd_run is None:
        return None
    argv = [systemd_run, *_scope_options(_CGROUP_PROBE_MB), os.path.realpath("/proc/self/exe"), "-I", "-S", "-c",
            _CGROUP_PROBE]
    try:
        probe = subprocess.run(argv, check=False, stdin=subprocess.DEVNULL, capture_output=True, timeout=20,
                               env=_scope_env({"PATH": "/usr/bin:/bin"}), start_new_session=True)
    except (OSError, subprocess.SubprocessError):
        return None
    ok = probe.returncode == 0 and probe.stdout == b"%d 0\n" % (_CGROUP_PROBE_MB * 1024 * 1024)
    return systemd_run if ok else None


def _scope_options(max_memory_mb: int) -> list[str]:
    return ["--user", "--scope", "--quiet", "--collect", "-p", f"MemoryMax={max_memory_mb}M",
            "-p", "MemorySwapMax=0", "--"]


def _scope_env(env: dict[str, str]) -> dict[str, str]:
    """``env`` plus what ``systemd-run`` needs to reach the user manager (dropped again before the target)."""
    return {**env, **{key: os.environ[key] for key in _SCOPE_ENV_KEYS if key in os.environ and key not in env}}


def _run(argv: list[str], *, cwd: Path, env: dict[str, str], timeout_s: int, max_memory_mb: int | None = None,
         max_output_bytes: int = DEFAULT_MAX_OUTPUT_BYTES, memory_cgroup: str | None = None) -> ProcessResult:
    """Run ``argv`` under the measuring parent. ``memory_cgroup`` (a probed ``systemd-run``) adds gate 3."""
    start = time.monotonic()
    cgroup = False
    run_env, prefix, dropped = env, [], ""
    if memory_cgroup is not None and max_memory_mb is not None:     # gate 3 needs a cap to apply
        cgroup = True
        run_env = _scope_env(env)
        prefix = [memory_cgroup, *_scope_options(max_memory_mb)]
        dropped = ",".join(sorted(key for key in (*_SCOPE_ENV_KEYS, *_SCOPE_SET_KEYS) if key not in env))
    read_fd, write_fd = os.pipe()
    try:
        try:
            proc = subprocess.Popen(
                [*prefix, os.path.realpath("/proc/self/exe"), "-I", "-S", "-c", _PEAK_WRAPPER, str(write_fd),
                 "cgroup" if cgroup else "-", dropped, *_with_memory_limit(argv, max_memory_mb)],
                cwd=cwd, env=run_env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                start_new_session=True, pass_fds=(write_fd,))
        finally:
            os.close(write_fd)              # only the measuring parent holds the write end
        result = _supervise(proc, start, timeout_s, max_memory_mb, max_output_bytes, read_fd, cgroup)
    finally:
        os.close(read_fd)
    return result


def _supervise(proc: subprocess.Popen, start: float, timeout_s: int, max_memory_mb: int | None,
               max_output_bytes: int, read_fd: int, cgroup: bool) -> ProcessResult:
    out: list[bytes] = []
    err = bytearray()
    overflow = threading.Event()

    def pump_out(stream) -> None:
        size = 0
        for block in iter(lambda: stream.read(65536), b""):
            if overflow.is_set():
                continue                    # drain only; nothing more is kept
            size += len(block)
            if size > max_output_bytes:
                overflow.set()
                continue
            out.append(block)

    def pump_err(stream) -> None:
        for block in iter(lambda: stream.read(65536), b""):
            err.extend(block)
            del err[:-STDERR_TAIL_BYTES]    # bounded tail only

    readers = [threading.Thread(target=pump_out, args=(proc.stdout,), daemon=True),
               threading.Thread(target=pump_err, args=(proc.stderr,), daemon=True)]
    for reader in readers:
        reader.start()
    deadline = start + timeout_s
    next_rss = start
    timed_out = False
    exceeded: str | None = None
    tree_peak_kib: int | None = None        # gate 1: peak of the sampled concurrent tree aggregate
    status = None
    while True:
        pid, status, _ = os.wait4(proc.pid, os.WNOHANG)
        if pid == proc.pid:
            break
        now = time.monotonic()
        if overflow.is_set():
            exceeded = "max_output_bytes"
        elif max_memory_mb is not None and now >= next_rss:
            next_rss = now + _RSS_POLL_S
            tree_kib = _tree_rss_kib(proc.pid)
            tree_peak_kib = tree_kib if tree_peak_kib is None else max(tree_peak_kib, tree_kib)
            if tree_kib > max_memory_mb * 1024:
                exceeded = "max_memory_mb"  # the tree as a whole is over the cap
        if exceeded is None and now >= deadline:
            timed_out = True
        if exceeded is not None or timed_out:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            _, status, _ = os.wait4(proc.pid, 0)
            break
        time.sleep(min(_RSS_POLL_S, 0.1))
    proc.returncode = os.waitstatus_to_exitcode(status) if status is not None else None
    try:  # reap anything left in the group (no stragglers survive the module build)
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass
    for reader in readers:
        reader.join(timeout=5)
    if exceeded is None and overflow.is_set():
        exceeded = "max_output_bytes"       # the process exited before the loop saw the overflow
    report = _read_peak_report(read_fd)
    if (exceeded is None and not timed_out and max_memory_mb is not None
            and _memory_breached(report, max_memory_mb, cgroup)):
        exceeded = "max_memory_mb"
    wall_ms = int((time.monotonic() - start) * 1000)
    observed = [kib for kib in (report.ru_maxrss_kib if report else None, tree_peak_kib) if kib is not None]
    peak = max(observed) // 1024 if observed else None
    killed = timed_out or exceeded is not None
    stdout = "" if exceeded == "max_output_bytes" else b"".join(out).decode("utf-8", "replace")
    return ProcessResult(None if killed else proc.returncode, stdout, bytes(err).decode("utf-8", "replace"),
                         timed_out, wall_ms, peak, exceeded)


def _jar_versions(directory: Path) -> dict[str, str]:
    found: dict[str, str] = {}
    if directory.is_dir():
        for name in sorted(os.listdir(directory)):
            match = _JAR_VERSION.match(name)
            if match:
                found.setdefault(match.group(1), match.group(2))
    return found


def _network_namespace_available() -> bool:
    unshare = shutil.which("unshare")
    if unshare is None:
        return False
    try:
        return subprocess.run([unshare, "--user", "--map-root-user", "--net", "true"], check=False, stdin=subprocess.DEVNULL,
                              capture_output=True, timeout=10).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


class JoernExecutor:
    """Real Joern boundary. ``expected_version`` pins the runtime (mismatch → unavailable).

    ``runtime_version`` is the detected, pinned Joern version. ``joern_version`` (what the pipeline uses)
    is ``None`` unless the runtime is present *and* a private network namespace is available: without
    isolation Joern is never run (``sandbox_refused``). ``isolate_network=False`` does not mean "run
    unisolated" — it only forces that refusal (there is no unisolated mode).
    """

    def __init__(self, joern_home: Path, java_home: Path, *, expected_version: str | None = None,
                 isolate_network: bool = True, max_output_bytes: int = DEFAULT_MAX_OUTPUT_BYTES) -> None:
        self.joern_home = Path(joern_home)
        self.java_home = Path(java_home)
        self._parse = self.joern_home / "joern-parse"
        self._joern = self.joern_home / "joern"
        version = _jar_versions(self.joern_home / "lib").get("joern-cli")
        present = self._parse.is_file() and self._joern.is_file() and (self.java_home / "bin" / "java").is_file()
        if not present or version is None or (expected_version is not None and version != expected_version):
            version = None
        self.runtime_version = version
        self._unshare = shutil.which("unshare") if isolate_network and _network_namespace_available() else None
        self.network_isolated = self._unshare is not None
        self.joern_version = version if self.network_isolated else None
        self.max_output_bytes = max_output_bytes
        self._memory_cgroup = _memory_cgroup_runner() if self.joern_version is not None else None

    def frontend_version(self, frontend: str) -> str | None:
        return _jar_versions(self.joern_home / "frontends" / frontend / "lib").get(frontend)

    def host_limits(self, max_memory_mb: int | None) -> dict[str, int | None]:
        return {
            "network_isolated": 1 if self.network_isolated else 0,
            "sandbox_refused": 1 if self.runtime_version is not None and not self.network_isolated else 0,
            "rlimit_data_mb": max_memory_mb,        # None = no memory cap applied (not "0")
            "rss_watchdog_mb": max_memory_mb,       # gate 1: tree-aggregate RSS (gate 2 rides along)
            "rss_watchdog_poll_ms": int(_RSS_POLL_S * 1000) if max_memory_mb is not None else None,
            "cgroup_memory_max_mb": max_memory_mb if self._memory_cgroup is not None else None,   # gate 3
            "max_output_bytes": self.max_output_bytes,
            "stderr_tail_bytes": STDERR_TAIL_BYTES,
        }

    def _env(self) -> dict[str, str]:
        return {
            "JAVA_HOME": str(self.java_home),
            "PATH": f"{self.java_home / 'bin'}:{self.joern_home}:/usr/bin:/bin",
            "HOME": os.environ.get("HOME", "/tmp"),
            "LANG": "C.UTF-8",
        }

    def _argv(self, argv: list[str]) -> list[str]:
        if self._unshare is None or self.joern_version is None:  # defence in depth: never run unisolated
            raise CpgSubstrateError("JOERN_UNAVAILABLE", "network isolation unavailable: refusing to run Joern")
        return [self._unshare, "--user", "--map-root-user", "--net", *argv]

    def parse(self, frontend: str, input_dir: Path, out_cpg: Path, timeout_s: int, *,
              max_memory_mb: int | None) -> ProcessResult:
        argv = [str(self._parse), "--language", FRONTEND_LANGUAGE_FLAG[frontend], str(input_dir), "-o", str(out_cpg)]
        return _run(self._argv(argv), cwd=out_cpg.parent, env=self._env(), timeout_s=timeout_s,
                    max_memory_mb=max_memory_mb, max_output_bytes=self.max_output_bytes,
                    memory_cgroup=self._memory_cgroup)

    def query(self, script: str, workdir: Path, timeout_s: int, *, max_memory_mb: int | None) -> ProcessResult:
        script_path = workdir / f"q{len(list(workdir.glob('q*.sc')))}.sc"
        argv = self._argv([str(self._joern), "--script", str(script_path)])  # refuses before writing anything
        script_path.write_text(script, "utf-8")
        return _run(argv, cwd=workdir, env=self._env(), timeout_s=timeout_s, max_memory_mb=max_memory_mb,
                    max_output_bytes=self.max_output_bytes, memory_cgroup=self._memory_cgroup)


@dataclass(frozen=True)
class BuildRun:
    build_outcome: str
    stage: str
    frontend_version: str | None
    structure_stdout: str | None
    flow_stdout: str | None
    flow_compiled: CompiledQueryV1 | None
    joern_input_root: str
    wall_ms: int | None
    peak_rss_mb: int | None
    cpg_bytes: int | None
    limit_exceeded: str | None = None


def build_module(executor: CpgExecutor, *, frontend: str, files: dict[str, bytes], policy: ResolvedPolicyV1,
                 parse_timeout_s: int, query_timeout_s: int, max_memory_mb: int | None = None,
                 max_cpg_bytes: int | None = None, workdir_base: Path | None = None) -> BuildRun:
    """Copy ``files`` (module-relative path → bytes) into a private dir, parse, run structure + flow queries.

    ``max_cpg_bytes`` caps the ``joern-parse`` output: a larger CPG is never queried (``BUILD_ERROR``,
    ``limit_exceeded="max_cpg_bytes"``)."""
    workdir = Path(tempfile.mkdtemp(prefix="oc-cpg-", dir=workdir_base))
    try:
        source_dir = workdir / "src"
        source_dir.mkdir()
        for relative, data in sorted(files.items()):
            target = source_dir / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        cpg_path = workdir / "cpg.bin"
        wall = 0
        peaks: list[int] = []

        def account(result: ProcessResult) -> None:
            nonlocal wall
            wall += result.wall_ms
            if result.peak_rss_mb is not None:
                peaks.append(result.peak_rss_mb)

        fe_version = executor.frontend_version(frontend)

        def done(outcome: str, stage: str, structure: str | None = None, flow: str | None = None,
                 compiled: CompiledQueryV1 | None = None, exceeded: str | None = None) -> BuildRun:
            size = cpg_path.stat().st_size if cpg_path.is_file() else None
            return BuildRun(outcome, stage, fe_version, structure, flow, compiled, str(source_dir), wall,
                            max(peaks) if peaks else None, size, exceeded)

        # A breached resource cap (LIMIT_EXCEEDED, §8) fails the stage closed: its output is never used.
        parsed = executor.parse(frontend, source_dir, cpg_path, parse_timeout_s, max_memory_mb=max_memory_mb)
        account(parsed)
        if parsed.limit_exceeded is not None:
            return done("BUILD_ERROR", "parse", exceeded=parsed.limit_exceeded)
        if parsed.timed_out:
            return done("PARSE_TIMEOUT", "parse")
        if parsed.returncode != 0 or not cpg_path.is_file():
            return done("BUILD_ERROR", "parse")
        if max_cpg_bytes is not None and cpg_path.stat().st_size > max_cpg_bytes:
            return done("BUILD_ERROR", "parse", exceeded="max_cpg_bytes")
        structure = executor.query(structure_query(str(cpg_path)), workdir, query_timeout_s, max_memory_mb=max_memory_mb)
        account(structure)
        if structure.limit_exceeded is not None:
            return done("QUERY_ERROR", "structure", exceeded=structure.limit_exceeded)
        if structure.timed_out:
            return done("QUERY_TIMEOUT", "structure", structure.stdout)
        if structure.returncode != 0 or STRUCTURE_DONE not in structure.stdout.split("\n"):
            return done("QUERY_ERROR", "structure", structure.stdout)
        compiled, script = flow_query(policy, str(cpg_path))
        flow = executor.query(script, workdir, query_timeout_s, max_memory_mb=max_memory_mb)
        account(flow)
        if flow.limit_exceeded is not None:
            return done("QUERY_ERROR", "flow", structure.stdout, exceeded=flow.limit_exceeded)
        if flow.timed_out:
            return done("QUERY_TIMEOUT", "flow", structure.stdout, flow.stdout, compiled)
        if flow.returncode != 0 or FLOW_DONE not in flow.stdout.split("\n"):
            return done("QUERY_ERROR", "flow", structure.stdout, flow.stdout, compiled)
        return done("PARSED", "", structure.stdout, flow.stdout, compiled)
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
