from __future__ import annotations

import argparse
import math
import os
import shlex
import shutil
import sys
from pathlib import Path

from . import __version__
from .core import RecoveryState, recovery_loop
from .shell_integration import install_shell_integration, uninstall_shell_integration


DEFAULT_RESUME_PROMPT = (
    "Continue the interrupted task from exactly where it stopped. "
    "Inspect the existing session and working tree first, do not repeat completed work, "
    "then finish the remaining work and verify the result."
)


def _backoff_schedule(value: str) -> tuple[float, ...]:
    try:
        schedule = tuple(float(item.strip()) for item in value.split(","))
    except ValueError as error:
        raise argparse.ArgumentTypeError("must be comma-separated seconds") from error
    if not schedule or any(not math.isfinite(item) or item <= 0 for item in schedule):
        raise argparse.ArgumentTypeError("all backoff values must be positive")
    return schedule


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(
        prog="kimi-auto-resume",
        description=(
            "Run a Kimi Code prompt and recover from usage limits or transient API errors."
        ),
        epilog=(
            "Transparent mode: run 'kimi-auto-resume install' once, then use the normal "
            "'kimi' command in every project. Use 'kimi-auto-resume uninstall' to remove it."
        ),
    )
    result.add_argument("prompt", nargs="?", help="Initial task prompt.")
    result.add_argument("--session", help="Resume this exact Kimi session ID.")
    result.add_argument(
        "--resume-prompt",
        default=DEFAULT_RESUME_PROMPT,
        help="Prompt sent after each quota reset.",
    )
    result.add_argument("--workdir", default=os.getcwd(), help="Project working directory.")
    result.add_argument("--kimi-binary", default="kimi", help="Kimi Code executable.")
    result.add_argument(
        "--state-file",
        help="Recovery state file (default: WORKDIR/.kimi-auto-resume/state.json).",
    )
    result.add_argument("--max-resumes", type=int, default=8)
    result.add_argument(
        "--fallback-wait",
        type=int,
        default=18_000,
        metavar="SECONDS",
        help="Wait used when Kimi's error has no reset timestamp (default: 5 hours).",
    )
    result.add_argument(
        "--buffer",
        type=int,
        default=15,
        metavar="SECONDS",
        help="Extra delay after the advertised reset time.",
    )
    result.add_argument(
        "--overload-backoff",
        type=_backoff_schedule,
        default=(30, 60, 120, 240, 300),
        metavar="SECONDS,...",
        help="Retry schedule for transient API errors.",
    )
    result.add_argument(
        "--overload-steady-wait",
        type=float,
        default=300,
        metavar="SECONDS",
        help="Wait after the overload backoff schedule is exhausted.",
    )
    result.add_argument(
        "--overload-jitter",
        type=float,
        default=15,
        metavar="PERCENT",
        help="Random jitter applied to transient-error waits (default: 15).",
    )
    result.add_argument(
        "--max-overload-wait",
        type=float,
        default=7200,
        metavar="SECONDS",
        help="Maximum cumulative transient-error wait (default: 2 hours).",
    )
    result.add_argument(
        "--kimi-arg",
        action="append",
        default=[],
        help="Additional argument passed to Kimi before --prompt; repeat as needed.",
    )
    result.add_argument(
        "--resume-state",
        action="store_true",
        help="Continue from an existing state file after this wrapper restarts.",
    )
    result.add_argument("--version", action="version", version=__version__)
    return result


def main(argv: list[str] | None = None) -> int:
    raw_args = list(sys.argv[1:] if argv is None else argv)
    if raw_args == ["install"]:
        try:
            rc_path = install_shell_integration()
        except RuntimeError as error:
            print(f"error: {error}", file=sys.stderr)
            return 1
        print(f"Installed transparent Kimi integration in {rc_path}.")
        print(f"Run: source {shlex.quote(str(rc_path))}")
        return 0
    if raw_args == ["uninstall"]:
        try:
            rc_path, removed = uninstall_shell_integration()
        except RuntimeError as error:
            print(f"error: {error}", file=sys.stderr)
            return 1
        action = "Removed" if removed else "No integration found in"
        print(f"{action} {rc_path}.")
        if removed:
            print("Open a new terminal to discard the currently loaded shell function.")
        return 0

    args = parser().parse_args(raw_args)
    workdir = Path(args.workdir).expanduser().resolve()
    if not workdir.is_dir():
        print(f"error: working directory does not exist: {workdir}", file=sys.stderr)
        return 2
    state_path = (
        Path(args.state_file).expanduser().resolve()
        if args.state_file
        else workdir / ".kimi-auto-resume" / "state.json"
    )

    if args.resume_state:
        if not state_path.is_file():
            print(f"error: state file does not exist: {state_path}", file=sys.stderr)
            return 2
        state = RecoveryState.load(state_path)
    else:
        if not args.prompt:
            print("error: PROMPT is required unless --resume-state is used.", file=sys.stderr)
            return 2
        state = RecoveryState(
            workdir=str(workdir),
            prompt=args.prompt,
            resume_prompt=args.resume_prompt,
            session_id=args.session,
        )

    if shutil.which(args.kimi_binary) is None:
        print(f"error: Kimi Code executable not found: {args.kimi_binary}", file=sys.stderr)
        return 127
    if (
        args.max_resumes < 0
        or args.fallback_wait <= 0
        or args.buffer < 0
        or not math.isfinite(args.overload_steady_wait)
        or args.overload_steady_wait <= 0
        or not math.isfinite(args.overload_jitter)
        or not 0 <= args.overload_jitter <= 100
        or not math.isfinite(args.max_overload_wait)
        or args.max_overload_wait <= 0
    ):
        print("error: invalid retry/wait configuration.", file=sys.stderr)
        return 2

    try:
        return recovery_loop(
            state,
            state_path=state_path,
            kimi_binary=args.kimi_binary,
            extra_args=args.kimi_arg,
            max_resumes=args.max_resumes,
            fallback_wait_seconds=args.fallback_wait,
            buffer_seconds=args.buffer,
            overload_backoff_seconds=args.overload_backoff,
            overload_steady_seconds=args.overload_steady_wait,
            overload_jitter_percent=args.overload_jitter,
            max_overload_wait_seconds=args.max_overload_wait,
        )
    except KeyboardInterrupt:
        # A wait is checkpointed before sleeping. Preserve that status so
        # --resume-state can continue the remaining wait after Ctrl-C/restart.
        if state.status not in {"waiting", "overload_waiting"}:
            state.status = "interrupted"
        state.save(state_path)
        print("\n[kimi-auto-resume] Interrupted; state was saved.", file=sys.stderr)
        return 130
    except RuntimeError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
