from __future__ import annotations

import json
import math
import os
import random
import re
import subprocess
import sys
import time
from collections import deque
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

USAGE_LIMIT_MARKERS = (
    "usage limit",
    "session limit",
    "weekly limit",
    "quota",
    "hit your limit",
    "额度",
    "限额",
    "配额",
    "用量上限",
)

TRANSIENT_ERROR_PATTERNS = (
    re.compile(r"\b(?:api\s+error|apierror)\s*:\s*(?:429|500|502|503|504|529)\b", re.I),
    re.compile(r'"(?:type|code)"\s*:\s*"(?:overloaded_error|server_error)"', re.I),
    re.compile(r"\b(?:overloaded_error|no healthy upstream)\b", re.I),
    re.compile(r"temporarily limiting requests", re.I),
)

ANSI_PATTERN = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07]*(?:\x07|\x1b\\))")
LIVE_TAIL_LINES = 20
RESET_GRACE = timedelta(hours=1)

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
    r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?(?:\s*\(([^)]+)\))?",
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
    overload_attempts: int = 0
    overload_wait_seconds: float = 0
    status: str = "running"
    last_output: str = ""

    @classmethod
    def load(cls, path: Path) -> RecoveryState:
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
    lowered = _live_tail(output).casefold()
    if "not your usage limit" in lowered:
        return False
    if any(marker in lowered for marker in USAGE_LIMIT_MARKERS):
        return True
    if any(pattern.search(lowered) for pattern in TRANSIENT_ERROR_PATTERNS):
        return False
    if "limit reached" in lowered:
        return True
    return "rate limit" in lowered and (
        "reset" in lowered
        or "retry after" in lowered
        or "try again" in lowered
        or "limit reached" in lowered
        or re.search(r"\b40[23]\b", lowered) is not None
    )


def _live_tail(output: str, lines: int = LIVE_TAIL_LINES) -> str:
    cleaned = ANSI_PATTERN.sub("", output).replace("\r", "")
    return "\n".join(cleaned.splitlines()[-lines:])


def is_transient_error(output: str) -> bool:
    tail = _live_tail(output)
    if TRANSIENT_ERROR_PATTERNS[0].search(tail):
        return True
    # Loose detail strings are only meaningful next to Kimi's terminal API
    # error render. This avoids retrying quoted prose or source-code fixtures.
    has_api_error = re.search(r"\b(?:api\s+error|apierror)\s*:", tail, re.I)
    return bool(has_api_error) and any(
        pattern.search(tail) for pattern in TRANSIENT_ERROR_PATTERNS[1:]
    )


def transient_wait_seconds(
    attempt_index: int,
    *,
    backoff_seconds: Sequence[float],
    steady_seconds: float,
    jitter_percent: float,
    rand: Callable[[], float] = random.random,
) -> float:
    base = (
        backoff_seconds[attempt_index]
        if attempt_index < len(backoff_seconds)
        else steady_seconds
    )
    factor = 1 + (rand() * 2 - 1) * (jitter_percent / 100)
    return max(0.0, base * factor)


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
        with index.open(encoding="utf-8") as records:
            for line in records:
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
        hour, minute, period, timezone_name = clock.groups()
        hour_value = int(hour)
        if period:
            if hour_value == 12:
                hour_value = 0
            if period.casefold() == "pm":
                hour_value += 12
        if hour_value <= 23 and int(minute or 0) <= 59:
            clock_timezone = now.tzinfo
            if timezone_name:
                try:
                    clock_timezone = ZoneInfo(timezone_name.strip())
                except (ValueError, ZoneInfoNotFoundError):
                    return None
            clock_now = now.astimezone(clock_timezone)
            candidate = clock_now.replace(
                hour=hour_value,
                minute=int(minute or 0),
                second=0,
                microsecond=0,
            )
            difference = candidate - clock_now
            if -RESET_GRACE < difference <= timedelta(0):
                candidate = clock_now
            elif candidate <= clock_now:
                candidate += timedelta(days=1)
            return candidate.astimezone(now.tzinfo)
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
        errors="replace",
        bufsize=1,
    )
    # Keep streaming output to the terminal without retaining an unbounded task
    # transcript in wrapper memory. Retry classification only needs the live tail.
    chunks: deque[str] = deque(maxlen=2048)
    session_id: str | None = None
    assert process.stdout is not None
    for line in process.stdout:
        chunks.append(line)
        session_id = extract_session_id(line) or session_id
        sys.stdout.write(line)
        sys.stdout.flush()
    returncode = process.wait()
    output = "".join(chunks)[-262_144:]
    return RunResult(returncode, output, session_id or extract_session_id(output))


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
    overload_backoff_seconds: Sequence[float] = (30, 60, 120, 240, 300),
    overload_steady_seconds: float = 300,
    overload_jitter_percent: float = 15,
    max_overload_wait_seconds: float = 7200,
    runner: Callable[..., RunResult] = run_kimi,
    sleeper: Callable[..., None] = wait_until,
    session_finder: Callable[[str], str | None] = find_latest_session_id,
    now: Callable[[], datetime] = lambda: datetime.now().astimezone(),
    rand: Callable[[], float] = random.random,
) -> int:
    if (
        not overload_backoff_seconds
        or any(
            not math.isfinite(value) or value <= 0
            for value in overload_backoff_seconds
        )
        or not math.isfinite(overload_steady_seconds)
        or overload_steady_seconds <= 0
        or not math.isfinite(overload_jitter_percent)
        or not 0 <= overload_jitter_percent <= 100
        or not math.isfinite(max_overload_wait_seconds)
        or max_overload_wait_seconds <= 0
    ):
        raise RuntimeError("Invalid transient-error retry configuration.")

    state.save(state_path)
    if state.status in {"waiting", "overload_waiting"} and state.reset_at is not None:
        reset = datetime.fromtimestamp(state.reset_at, timezone.utc).astimezone(now().tzinfo)
        if reset > now():
            print(f"[kimi-auto-resume] Restored wait; resuming at {reset.isoformat()}.")
            restored_buffer = 0 if state.status == "overload_waiting" else buffer_seconds
            sleeper(reset, buffer_seconds=restored_buffer)
        state.status = "running"
        state.save(state_path)

    while True:
        active_prompt = (
            state.prompt
            if state.attempts == 0 and state.overload_attempts == 0
            else state.resume_prompt
        )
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
        usage_limited = is_limit_error(result.output)
        transient = is_transient_error(result.output)
        if result.returncode == 0 or not (usage_limited or transient):
            state.status = "completed" if result.returncode == 0 else "failed"
            state.reset_at = None
            state.save(state_path)
            return result.returncode

        if state.session_id is None:
            state.status = "failed"
            state.save(state_path)
            raise RuntimeError(
                "Detected a retryable failure but could not find the Kimi session ID. "
                "Start with --session ID or use a Kimi version that prints a resume hint."
            )

        # Subscription usage limits take precedence if both signals appear. API
        # overloads are seconds-scale failures and use an independent retry budget.
        if transient and not usage_limited:
            wait_seconds = transient_wait_seconds(
                state.overload_attempts,
                backoff_seconds=overload_backoff_seconds,
                steady_seconds=overload_steady_seconds,
                jitter_percent=overload_jitter_percent,
                rand=rand,
            )
            if state.overload_wait_seconds + wait_seconds > max_overload_wait_seconds:
                state.status = "overload_exhausted"
                state.reset_at = None
                state.save(state_path)
                raise RuntimeError(
                    "Reached the transient-error cumulative wait limit "
                    f"({max_overload_wait_seconds:g} seconds)."
                )
            state.overload_attempts += 1
            state.overload_wait_seconds += wait_seconds
            reset = now() + timedelta(seconds=wait_seconds)
            state.reset_at = reset.timestamp()
            state.status = "overload_waiting"
            state.save(state_path)
            print(
                "[kimi-auto-resume] Transient API error detected; "
                f"retrying in {wait_seconds:.1f}s (attempt {state.overload_attempts})."
            )
            sleeper(reset, buffer_seconds=0)
            state.status = "running"
            state.save(state_path)
            continue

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
