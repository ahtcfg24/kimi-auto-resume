from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Sequence


LIMIT_MARKERS = (
    "usage limit",
    "rate limit",
    "quota",
    "limit reached",
    "hit your limit",
    "额度",
    "限额",
    "配额",
    "用量上限",
)

SESSION_PATTERNS = (
    re.compile(r"To resume this session:\s*kimi\s+(?:-r|--session)\s+([^\s]+)", re.I),
    re.compile(r'"session_id"\s*:\s*"([^"]+)"', re.I),
    re.compile(r"\bsession(?:_id|\s+id)?\s*[:=]\s*([0-9A-Za-z_-]{6,})", re.I),
)

UNIX_RESET_PATTERNS = (
    re.compile(r"(?:reset(?:s|_at)?|retry(?:_at| after)?)[^0-9]{0,20}(\d{10,13})", re.I),
    re.compile(r"(?:恢复|重置)[^0-9]{0,20}(\d{10,13})"),
)

ISO_RESET_PATTERN = re.compile(
    r"(?:reset(?:s|_at)?|retry(?:_at| after)?|恢复|重置)"
    r"[^0-9]{0,24}"
    r"(\d{4}-\d{2}-\d{2}[T\s]\d{2}:\d{2}(?::\d{2})?(?:Z|[+-]\d{2}:?\d{2})?)",
    re.I,
)

DATE_TIME_PATTERN = re.compile(
    r"(?:reset(?:s|_at)?|retry(?:_at| after)?|恢复|重置)"
    r"[^0-9]{0,24}"
    r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})[ T](\d{1,2}):(\d{2})(?::(\d{2}))?",
    re.I,
)

CLOCK_PATTERN = re.compile(
    r"(?:reset(?:s|_at)?|retry(?:_at| after)?|恢复|重置|可用)"
    r"[^0-9]{0,24}"
    r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?",
    re.I,
)

DURATION_PATTERN = re.compile(
    r"(?:try again|retry|after|等待|稍后|恢复)[^0-9]{0,16}"
    r"(?:(\d+)\s*(?:h|hr|hrs|hour|hours|小时))?"
    r"\s*(?:(\d+)\s*(?:m|min|mins|minute|minutes|分钟))?"
    r"\s*(?:(\d+)\s*(?:s|sec|secs|second|seconds|秒))?",
    re.I,
)


@dataclass
class RecoveryState:
    workdir: str
    prompt: str
    resume_prompt: str
    session_id: str | None = None
    reset_at: float | None = None
    attempts: int = 0
    status: str = "running"
    last_output: str = ""

    @classmethod
    def load(cls, path: Path) -> "RecoveryState":
        return cls(**json.loads(path.read_text(encoding="utf-8")))

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_text(
            json.dumps(asdict(self), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary, path)


@dataclass(frozen=True)
class RunResult:
    returncode: int
    output: str
    session_id: str | None


def is_limit_error(output: str) -> bool:
    lowered = output.casefold()
    return any(marker in lowered for marker in LIMIT_MARKERS)


def extract_session_id(output: str) -> str | None:
    for pattern in SESSION_PATTERNS:
        match = pattern.search(output)
        if match:
            return match.group(1).strip().rstrip(".,;")
    return None


def find_latest_session_id(
    workdir: str,
    *,
    kimi_home: Path | None = None,
) -> str | None:
    home = kimi_home or Path(
        os.environ.get("KIMI_CODE_HOME", Path.home() / ".kimi-code")
    )
    index = home.expanduser() / "session_index.jsonl"
    if not index.is_file():
        return None
    target = Path(workdir).resolve()
    latest: str | None = None
    try:
        for line in index.read_text(encoding="utf-8").splitlines():
            try:
                record = json.loads(line)
                record_workdir = record.get("workDir")
                session_id = record.get("sessionId")
                if (
                    isinstance(record_workdir, str)
                    and isinstance(session_id, str)
                    and Path(record_workdir).resolve() == target
                ):
                    latest = session_id
            except (json.JSONDecodeError, OSError, TypeError):
                continue
    except OSError:
        return None
    return latest


def _local_timezone():
    return datetime.now().astimezone().tzinfo


def parse_reset_time(output: str, *, now: datetime | None = None) -> datetime | None:
    now = now or datetime.now().astimezone()
    if now.tzinfo is None:
        now = now.replace(tzinfo=_local_timezone())

    for pattern in UNIX_RESET_PATTERNS:
        match = pattern.search(output)
        if match:
            raw = int(match.group(1))
            if raw > 10_000_000_000:
                raw /= 1000
            return datetime.fromtimestamp(raw, timezone.utc).astimezone(now.tzinfo)

    iso = ISO_RESET_PATTERN.search(output)
    if iso:
        value = iso.group(1).replace(" ", "T")
        if value.endswith("Z"):
            value = value[:-1] + "+00:00"
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=now.tzinfo)
        return parsed.astimezone(now.tzinfo)

    full = DATE_TIME_PATTERN.search(output)
    if full:
        year, month, day, hour, minute, second = full.groups()
        return datetime(
            int(year),
            int(month),
            int(day),
            int(hour),
            int(minute),
            int(second or 0),
            tzinfo=now.tzinfo,
        )

    duration = DURATION_PATTERN.search(output)
    if duration and any(duration.groups()):
        hours, minutes, seconds = (int(value or 0) for value in duration.groups())
        if hours or minutes or seconds:
            return now + timedelta(hours=hours, minutes=minutes, seconds=seconds)

    clock = CLOCK_PATTERN.search(output)
    if clock:
        hour, minute, period = clock.groups()
        hour_value = int(hour)
        if period:
            if hour_value == 12:
                hour_value = 0
            if period.casefold() == "pm":
                hour_value += 12
        if hour_value <= 23 and int(minute or 0) <= 59:
            candidate = now.replace(
                hour=hour_value,
                minute=int(minute or 0),
                second=0,
                microsecond=0,
            )
            if candidate <= now:
                candidate += timedelta(days=1)
            return candidate
    return None


def build_kimi_command(
    kimi_binary: str,
    prompt: str,
    session_id: str | None,
    extra_args: Sequence[str] = (),
) -> list[str]:
    command = [kimi_binary]
    if session_id:
        command.extend(["--session", session_id])
    command.extend(extra_args)
    command.extend(["--prompt", prompt])
    return command


def run_kimi(
    command: Sequence[str],
    *,
    workdir: str,
    env: dict[str, str] | None = None,
) -> RunResult:
    process = subprocess.Popen(
        list(command),
        cwd=workdir,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )
    chunks: list[str] = []
    assert process.stdout is not None
    for line in process.stdout:
        chunks.append(line)
        sys.stdout.write(line)
        sys.stdout.flush()
    returncode = process.wait()
    output = "".join(chunks)
    return RunResult(returncode, output, extract_session_id(output))


def wait_until(
    reset_at: datetime,
    *,
    buffer_seconds: int,
    sleep: Callable[[float], None] = time.sleep,
    now: Callable[[], datetime] = lambda: datetime.now().astimezone(),
) -> None:
    target = reset_at + timedelta(seconds=buffer_seconds)
    while True:
        remaining = (target - now()).total_seconds()
        if remaining <= 0:
            return
        sleep(min(remaining, 60))


def recovery_loop(
    state: RecoveryState,
    *,
    state_path: Path,
    kimi_binary: str,
    extra_args: Sequence[str],
    max_resumes: int,
    fallback_wait_seconds: int,
    buffer_seconds: int,
    runner: Callable[..., RunResult] = run_kimi,
    sleeper: Callable[..., None] = wait_until,
    session_finder: Callable[[str], str | None] = find_latest_session_id,
    now: Callable[[], datetime] = lambda: datetime.now().astimezone(),
) -> int:
    state.save(state_path)
    if state.status == "waiting" and state.reset_at is not None:
        reset = datetime.fromtimestamp(state.reset_at, timezone.utc).astimezone(now().tzinfo)
        if reset > now():
            print(f"[kimi-auto-resume] Restored wait; resuming at {reset.isoformat()}.")
            sleeper(reset, buffer_seconds=buffer_seconds)
        state.status = "running"
        state.save(state_path)

    while True:
        active_prompt = state.prompt if state.attempts == 0 else state.resume_prompt
        command = build_kimi_command(
            kimi_binary,
            active_prompt,
            state.session_id,
            extra_args,
        )
        result = runner(command, workdir=state.workdir)
        state.last_output = result.output[-16_384:]
        state.session_id = (
            result.session_id or state.session_id or session_finder(state.workdir)
        )

        # A successful Kimi run is authoritative. Completed task summaries can
        # legitimately mention an earlier quota interruption, which must not
        # schedule another resume.
        if result.returncode == 0 or not is_limit_error(result.output):
            state.status = "completed" if result.returncode == 0 else "failed"
            state.reset_at = None
            state.save(state_path)
            return result.returncode

        if state.session_id is None:
            state.status = "failed"
            state.save(state_path)
            raise RuntimeError(
                "Detected a usage limit but could not find the Kimi session ID. "
                "Start with --session ID or use a Kimi version that prints a resume hint."
            )
        if state.attempts >= max_resumes:
            state.status = "exhausted"
            state.save(state_path)
            raise RuntimeError(f"Reached maximum resume attempts ({max_resumes}).")

        reset = parse_reset_time(result.output, now=now())
        if reset is None:
            reset = now() + timedelta(seconds=fallback_wait_seconds)
        state.attempts += 1
        state.reset_at = reset.timestamp()
        state.status = "waiting"
        state.save(state_path)
        print(f"[kimi-auto-resume] Limit detected; resuming at {reset.isoformat()}.")
        sleeper(reset, buffer_seconds=buffer_seconds)
        state.status = "running"
        state.save(state_path)
