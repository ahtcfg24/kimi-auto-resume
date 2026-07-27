from __future__ import annotations

import math
import os
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Sequence
from datetime import datetime, timedelta
from pathlib import Path

from .core import (
    RecoveryState,
    is_limit_error,
    is_transient_error,
    parse_reset_time,
    recovery_loop,
    transient_wait_seconds,
)

PASSTHROUGH_COMMANDS = {
    "acp",
    "doctor",
    "export",
    "login",
    "migrate",
    "provider",
    "server",
    "upgrade",
    "update",
    "vis",
    "web",
}
RESUME_MESSAGE = "继续刚才因限制中断的任务。先检查当前会话状态，只完成尚未完成的工作。"
WORKING_PATTERN = re.compile(
    r"(?:esc\s+to\s+interrupt|retrying\s+in|attempt\s+\d+\s*/\s*\d+)",
    re.I,
)


def _env_seconds(name: str, default: float, *, minimum: float = 0) -> float:
    try:
        value = float(os.environ.get(name, default))
    except ValueError:
        return default
    return value if math.isfinite(value) and value >= minimum else default


def find_real_kimi(env: dict[str, str] | None = None) -> str | None:
    env = env or os.environ
    configured = env.get("KIMI_AUTO_RESUME_REAL_BINARY")
    if configured and Path(configured).is_file():
        return str(Path(configured).expanduser().resolve())

    current = Path(sys.argv[0]).resolve()
    for directory in env.get("PATH", "").split(os.pathsep):
        candidate = Path(directory or os.curdir) / "kimi"
        if not candidate.is_file() or not os.access(candidate, os.X_OK):
            continue
        try:
            if candidate.resolve() == current:
                continue
        except OSError:
            continue
        return str(candidate.resolve())
    return None


def should_monitor(args: Sequence[str]) -> bool:
    if any(arg in {"-h", "--help", "-V", "--version"} for arg in args):
        return False
    return not any(arg in PASSTHROUGH_COMMANDS for arg in args if not arg.startswith("-"))


def _prompt_invocation(args: Sequence[str]) -> tuple[str, str | None, list[str]] | None:
    prompt: str | None = None
    session_id: str | None = None
    extra: list[str] = []
    index = 0
    while index < len(args):
        argument = args[index]
        if argument in {"-p", "--prompt"}:
            if index + 1 >= len(args):
                return None
            prompt = args[index + 1]
            index += 2
            continue
        if argument.startswith("--prompt="):
            prompt = argument.split("=", 1)[1]
            index += 1
            continue
        if argument in {"-S", "--session"} and index + 1 < len(args):
            session_id = args[index + 1]
            index += 2
            continue
        if argument.startswith("--session="):
            session_id = argument.split("=", 1)[1]
            index += 1
            continue
        extra.append(argument)
        index += 1
    return (prompt, session_id, extra) if prompt is not None else None


def _log(message: str) -> None:
    path = Path.home() / ".kimi-auto-resume" / "monitor.log"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as stream:
            stamp = datetime.now().astimezone().isoformat(timespec="seconds")
            stream.write(f"{stamp} {message}\n")
    except OSError:
        pass


def _capture_pane(pane: str) -> str | None:
    try:
        result = subprocess.run(
            ["tmux", "capture-pane", "-t", pane, "-p", "-J", "-S", "-120"],
            text=True,
            capture_output=True,
            timeout=5,
            check=True,
        )
        return result.stdout
    except (OSError, subprocess.SubprocessError):
        return None


def _wait_while_alive(child: subprocess.Popen[object], target: datetime) -> bool:
    while child.poll() is None:
        remaining = (target - datetime.now().astimezone()).total_seconds()
        if remaining <= 0:
            return True
        time.sleep(min(remaining, 5))
    return False


def _safe_send_continue(pane: str, child: subprocess.Popen[object]) -> bool:
    if child.poll() is not None:
        return False
    try:
        foreground = subprocess.run(
            ["tmux", "display-message", "-t", pane, "-p", "#{pane_current_command}"],
            text=True,
            capture_output=True,
            timeout=5,
            check=True,
        ).stdout.strip().casefold()
        if "kimi" not in foreground:
            _log(f"resume skipped: foreground process is {foreground or 'unknown'}")
            return False
        subprocess.run(
            ["tmux", "send-keys", "-t", pane, "-l", RESUME_MESSAGE],
            timeout=5,
            check=True,
        )
        time.sleep(0.15)
        subprocess.run(
            ["tmux", "send-keys", "-t", pane, "Enter"],
            timeout=5,
            check=True,
        )
        return True
    except (OSError, subprocess.SubprocessError):
        return False


def _monitor(pane: str, child: subprocess.Popen[object]) -> None:
    poll_seconds = _env_seconds("KIMI_AUTO_RESUME_POLL_SECONDS", 5, minimum=0.1)
    buffer_seconds = _env_seconds("KIMI_AUTO_RESUME_BUFFER_SECONDS", 15)
    fallback_seconds = _env_seconds("KIMI_AUTO_RESUME_FALLBACK_SECONDS", 18_000, minimum=1)
    handled = False
    overload_attempts = 0
    overload_wait = 0.0
    while child.poll() is None:
        screen = _capture_pane(pane)
        if screen is None:
            time.sleep(poll_seconds)
            continue
        if WORKING_PATTERN.search("\n".join(screen.splitlines()[-20:])):
            time.sleep(poll_seconds)
            continue
        limited = is_limit_error(screen)
        overloaded = is_transient_error(screen)
        if not (limited or overloaded):
            handled = False
            overload_attempts = 0
            overload_wait = 0
            time.sleep(poll_seconds)
            continue
        if handled:
            time.sleep(poll_seconds)
            continue

        now = datetime.now().astimezone()
        if limited:
            live_screen = "\n".join(screen.splitlines()[-40:])
            reset = parse_reset_time(live_screen, now=now) or now + timedelta(
                seconds=fallback_seconds
            )
            target = reset + timedelta(seconds=buffer_seconds)
            _log(f"usage limit detected; waiting until {target.isoformat()}")
        else:
            delay = transient_wait_seconds(
                overload_attempts,
                backoff_seconds=(30, 60, 120, 240, 300),
                steady_seconds=300,
                jitter_percent=15,
            )
            if overload_wait + delay > 7200:
                _log("transient error retry stopped: cumulative wait cap reached")
                return
            overload_attempts += 1
            overload_wait += delay
            target = now + timedelta(seconds=delay)
            _log(f"transient API error detected; retrying in {delay:.1f}s")

        if not _wait_while_alive(child, target):
            return
        handled = True
        if _safe_send_continue(pane, child):
            _log("resume message submitted")
        else:
            _log("resume message not submitted because safety checks failed")
        time.sleep(poll_seconds)


def _run_inside_tmux(real_kimi: str, args: Sequence[str]) -> int:
    child = subprocess.Popen([real_kimi, *args])
    pane = os.environ.get("TMUX_PANE")
    monitor = None
    if pane:
        monitor = threading.Thread(target=_monitor, args=(pane, child), daemon=True)
        monitor.start()
    try:
        return child.wait()
    except KeyboardInterrupt:
        return child.wait()


def _run_new_tmux(real_kimi: str, args: Sequence[str]) -> int:
    session = f"kimi-auto-resume-{os.getpid()}-{int(time.time())}"
    inner_args = [
        sys.executable,
        "-m",
        "kimi_auto_resume.transparent",
        "--inside-tmux",
        "--",
        *args,
    ]
    env = os.environ.copy()
    env["KIMI_AUTO_RESUME_REAL_BINARY"] = real_kimi
    env["KIMI_AUTO_RESUME_ACTIVE"] = "1"
    try:
        version_output = subprocess.run(
            ["tmux", "-V"], text=True, capture_output=True, timeout=5, check=True
        ).stdout
        match = re.search(r"tmux\s+(\d+(?:\.\d+)?)", version_output)
        tmux_version = float(match.group(1)) if match else 0
    except (OSError, ValueError, subprocess.SubprocessError):
        tmux_version = 0

    tmux_args = ["tmux", "new-session", "-s", session]
    if tmux_version >= 3:
        for key, value in env.items():
            if not key.startswith("TMUX"):
                tmux_args.extend(["-e", f"{key}={value}"])
        command = shlex.join(inner_args)
    else:
        # Old tmux servers retain the environment from when the server started.
        # Prefix the inner command so Kimi receives the current credentials/PATH.
        assignments = [f"{key}={value}" for key, value in env.items() if not key.startswith("TMUX")]
        command = shlex.join(["env", *assignments, *inner_args])
    tmux_args.append(command)
    return subprocess.run(
        tmux_args,
        env=env,
    ).returncode


def _run_prompt_mode(real_kimi: str, invocation: tuple[str, str | None, list[str]]) -> int:
    prompt, session_id, extra_args = invocation
    state_path = Path.cwd() / ".kimi-auto-resume" / "state.json"
    state = RecoveryState(
        workdir=str(Path.cwd()),
        prompt=prompt,
        resume_prompt=RESUME_MESSAGE,
        session_id=session_id,
    )
    try:
        return recovery_loop(
            state,
            state_path=state_path,
            kimi_binary=real_kimi,
            extra_args=extra_args,
            max_resumes=8,
            fallback_wait_seconds=int(
                _env_seconds("KIMI_AUTO_RESUME_FALLBACK_SECONDS", 18_000, minimum=1)
            ),
            buffer_seconds=int(_env_seconds("KIMI_AUTO_RESUME_BUFFER_SECONDS", 15)),
        )
    except KeyboardInterrupt:
        if state.status not in {"waiting", "overload_waiting"}:
            state.status = "interrupted"
        state.save(state_path)
        return 130
    except RuntimeError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


def main(argv: Sequence[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    inside_tmux = False
    if args[:2] == ["--inside-tmux", "--"]:
        inside_tmux = True
        args = args[2:]

    real_kimi = find_real_kimi()
    if real_kimi is None:
        print("error: real Kimi Code executable could not be found", file=sys.stderr)
        return 127
    prompt_invocation = _prompt_invocation(args)
    if prompt_invocation is not None:
        return _run_prompt_mode(real_kimi, prompt_invocation)
    if any(argument in {"-p", "--prompt"} for argument in args):
        return subprocess.run([real_kimi, *args]).returncode
    if not should_monitor(args):
        return subprocess.run([real_kimi, *args]).returncode
    if shutil.which("tmux") is None:
        print(
            "[kimi-auto-resume] tmux is unavailable; starting Kimi without automatic recovery.",
            file=sys.stderr,
        )
        return subprocess.run([real_kimi, *args]).returncode
    if inside_tmux or os.environ.get("TMUX"):
        return _run_inside_tmux(real_kimi, args)
    return _run_new_tmux(real_kimi, args)


if __name__ == "__main__":
    raise SystemExit(main())
