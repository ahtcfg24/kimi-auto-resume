from __future__ import annotations

import argparse
import os
import shutil
import sys
from pathlib import Path

from . import __version__
from .core import RecoveryState, recovery_loop


DEFAULT_RESUME_PROMPT = (
    "Continue the interrupted task from exactly where it stopped. "
    "Inspect the existing session and working tree first, do not repeat completed work, "
    "then finish the remaining work and verify the result."
)


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(
        prog="kimi-auto-resume",
        description="Run a Kimi Code prompt and resume it after usage limits reset.",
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
    args = parser().parse_args(argv)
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
    if args.max_resumes < 0 or args.fallback_wait <= 0 or args.buffer < 0:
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
        )
    except KeyboardInterrupt:
        state.status = "interrupted"
        state.save(state_path)
        print("\n[kimi-auto-resume] Interrupted; state was saved.", file=sys.stderr)
        return 130
    except RuntimeError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
