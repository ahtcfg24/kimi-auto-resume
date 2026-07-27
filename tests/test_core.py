from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from kimi_auto_resume.cli import main as cli_main
from kimi_auto_resume.core import (
    RecoveryState,
    RunResult,
    build_kimi_command,
    extract_session_id,
    find_latest_session_id,
    is_limit_error,
    is_transient_error,
    parse_reset_time,
    recovery_loop,
    transient_wait_seconds,
)


NOW = datetime(2026, 7, 25, 12, 0, tzinfo=timezone.utc)


class ParsingTests(unittest.TestCase):
    def test_detects_english_and_chinese_limits(self):
        self.assertTrue(is_limit_error("Rate limit reached"))
        self.assertTrue(is_limit_error("本周期额度已用完"))
        self.assertFalse(is_limit_error("Task completed"))

    def test_distinguishes_api_overload_from_subscription_limit(self):
        output = "API Error: 429 temporarily limiting requests (not your usage limit)"
        self.assertTrue(is_transient_error(output))
        self.assertFalse(is_limit_error(output))
        self.assertFalse(is_limit_error("API Error: 429 Rate limit reached"))

    def test_transient_detection_is_anchored_to_live_tail(self):
        stale = "API Error: 529 overloaded_error\n" + "\n".join(
            f"normal output {index}" for index in range(25)
        )
        self.assertFalse(is_transient_error(stale))
        self.assertFalse(is_transient_error("return res.status(503)"))
        self.assertFalse(is_transient_error("document overloaded_error handling"))

    def test_backoff_uses_schedule_steady_state_and_jitter(self):
        options = {
            "backoff_seconds": (30, 60),
            "steady_seconds": 120,
            "jitter_percent": 10,
        }
        self.assertEqual(transient_wait_seconds(0, **options, rand=lambda: 0.5), 30)
        self.assertEqual(transient_wait_seconds(3, **options, rand=lambda: 1), 132)

    def test_extracts_current_kimi_resume_hint(self):
        output = "To resume this session: kimi -r ses_abc123\n"
        self.assertEqual(extract_session_id(output), "ses_abc123")

    def test_parses_unix_milliseconds(self):
        parsed = parse_reset_time("rate limit; reset_at: 1784970000000", now=NOW)
        self.assertEqual(parsed, datetime.fromtimestamp(1784970000, timezone.utc))

    def test_parses_iso_time(self):
        parsed = parse_reset_time(
            "quota exhausted, resets 2026-07-26T03:15:00+08:00",
            now=NOW,
        )
        self.assertEqual(parsed.isoformat(), "2026-07-25T19:15:00+00:00")

    def test_parses_clock_and_moves_to_tomorrow(self):
        parsed = parse_reset_time("You've hit your limit · resets 9am", now=NOW)
        self.assertEqual(parsed, datetime(2026, 7, 26, 9, 0, tzinfo=timezone.utc))

    def test_just_passed_reset_uses_grace_window(self):
        parsed = parse_reset_time(
            "usage limit resets 11:30",
            now=NOW,
        )
        self.assertEqual(parsed, NOW)

    def test_parses_iana_timezone(self):
        parsed = parse_reset_time(
            "usage limit resets 9pm (Asia/Shanghai)",
            now=NOW,
        )
        self.assertEqual(parsed, datetime(2026, 7, 25, 13, 0, tzinfo=timezone.utc))

    def test_parses_duration(self):
        parsed = parse_reset_time("Please try again after 2h 30m", now=NOW)
        self.assertEqual(parsed, NOW + timedelta(hours=2, minutes=30))

    def test_finds_latest_session_for_resolved_workdir(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory) / "kimi-home"
            home.mkdir()
            workdir = Path(directory) / "project"
            workdir.mkdir()
            (home / "session_index.jsonl").write_text(
                "\n".join(
                    [
                        json.dumps({"sessionId": "old", "workDir": str(workdir)}),
                        "{broken",
                        json.dumps({"sessionId": "other", "workDir": "/tmp/other"}),
                        json.dumps({"sessionId": "new", "workDir": str(workdir.resolve())}),
                    ]
                )
            )
            self.assertEqual(
                find_latest_session_id(str(workdir), kimi_home=home),
                "new",
            )


class RecoveryLoopTests(unittest.TestCase):
    def test_transient_error_retries_with_separate_backoff_budget(self):
        calls = []
        results = iter(
            [
                RunResult(
                    1,
                    "API Error: 529 overloaded_error\n"
                    "To resume this session: kimi -r ses_overload\n",
                    "ses_overload",
                ),
                RunResult(0, "done", "ses_overload"),
            ]
        )
        waits = []

        def runner(command, *, workdir):
            calls.append(list(command))
            return next(results)

        with tempfile.TemporaryDirectory() as directory:
            state_path = Path(directory) / "state.json"
            code = recovery_loop(
                RecoveryState(directory, "initial", "resume"),
                state_path=state_path,
                kimi_binary="kimi",
                extra_args=(),
                max_resumes=0,
                fallback_wait_seconds=60,
                buffer_seconds=5,
                overload_backoff_seconds=(30,),
                overload_jitter_percent=0,
                runner=runner,
                sleeper=lambda reset, *, buffer_seconds: waits.append(
                    (reset, buffer_seconds)
                ),
                session_finder=lambda _: None,
                now=lambda: NOW,
            )
            saved = json.loads(state_path.read_text())

        self.assertEqual(code, 0)
        self.assertEqual(calls[1][0:3], ["kimi", "--session", "ses_overload"])
        self.assertEqual(calls[1][-1], "resume")
        self.assertEqual(waits, [(NOW + timedelta(seconds=30), 0)])
        self.assertEqual(saved["attempts"], 0)
        self.assertEqual(saved["overload_attempts"], 1)
        self.assertEqual(saved["overload_wait_seconds"], 30)

    def test_transient_error_stops_at_cumulative_wait_cap(self):
        def runner(command, *, workdir):
            return RunResult(1, "API Error: 503 no healthy upstream", "ses_cap")

        with tempfile.TemporaryDirectory() as directory:
            state_path = Path(directory) / "state.json"
            with self.assertRaisesRegex(RuntimeError, "cumulative wait limit"):
                recovery_loop(
                    RecoveryState(directory, "initial", "resume"),
                    state_path=state_path,
                    kimi_binary="kimi",
                    extra_args=(),
                    max_resumes=1,
                    fallback_wait_seconds=60,
                    buffer_seconds=0,
                    overload_backoff_seconds=(30,),
                    overload_jitter_percent=0,
                    max_overload_wait_seconds=20,
                    runner=runner,
                    session_finder=lambda _: None,
                    now=lambda: NOW,
                )
            saved = json.loads(state_path.read_text())

        self.assertEqual(saved["status"], "overload_exhausted")
        self.assertEqual(saved["overload_attempts"], 0)

    def test_successful_summary_mentioning_quota_is_not_retried(self):
        calls = []
        waits = []

        def runner(command, *, workdir):
            calls.append(list(command))
            return RunResult(
                0,
                "The task was interrupted by quota limits, then completed successfully.",
                "ses_completed",
            )

        with tempfile.TemporaryDirectory() as directory:
            state_path = Path(directory) / "state.json"
            code = recovery_loop(
                RecoveryState(directory, "finish it", "continue"),
                state_path=state_path,
                kimi_binary="kimi",
                extra_args=(),
                max_resumes=2,
                fallback_wait_seconds=60,
                buffer_seconds=0,
                runner=runner,
                sleeper=lambda *args, **kwargs: waits.append(args),
                session_finder=lambda _: None,
                now=lambda: NOW,
            )
            saved = json.loads(state_path.read_text())

        self.assertEqual(code, 0)
        self.assertEqual(len(calls), 1)
        self.assertEqual(waits, [])
        self.assertEqual(saved["status"], "completed")
        self.assertIsNone(saved["reset_at"])

    def test_uses_exact_session_and_resumes_after_limit(self):
        calls: list[list[str]] = []
        results = iter(
            [
                RunResult(
                    1,
                    "Usage limit reached; retry after 1s\n"
                    "To resume this session: kimi -r ses_exact\n",
                    "ses_exact",
                ),
                RunResult(0, "done\nTo resume this session: kimi -r ses_exact\n", "ses_exact"),
            ]
        )

        def runner(command, *, workdir):
            calls.append(list(command))
            return next(results)

        waits = []

        def sleeper(reset, *, buffer_seconds):
            waits.append((reset, buffer_seconds))

        with tempfile.TemporaryDirectory() as directory:
            state_path = Path(directory) / "state.json"
            state = RecoveryState(
                workdir=directory,
                prompt="build it",
                resume_prompt="continue safely",
            )
            code = recovery_loop(
                state,
                state_path=state_path,
                kimi_binary="kimi",
                extra_args=("--model", "kimi-code"),
                max_resumes=2,
                fallback_wait_seconds=60,
                buffer_seconds=3,
                runner=runner,
                sleeper=sleeper,
                session_finder=lambda _: None,
                now=lambda: NOW,
            )
            saved = json.loads(state_path.read_text())

        self.assertEqual(code, 0)
        self.assertEqual(
            calls[0],
            ["kimi", "--model", "kimi-code", "--prompt", "build it"],
        )
        self.assertEqual(
            calls[1],
            [
                "kimi",
                "--session",
                "ses_exact",
                "--model",
                "kimi-code",
                "--prompt",
                "continue safely",
            ],
        )
        self.assertEqual(len(waits), 1)
        self.assertEqual(saved["status"], "completed")
        self.assertEqual(saved["attempts"], 1)

    def test_command_does_not_use_yolo_by_default(self):
        command = build_kimi_command("kimi", "continue", "ses_1")
        self.assertNotIn("--yolo", command)
        self.assertEqual(command, ["kimi", "--session", "ses_1", "--prompt", "continue"])

    def test_restored_wait_is_honored_before_resume(self):
        events = []

        def sleeper(reset, *, buffer_seconds):
            events.append(("wait", reset, buffer_seconds))

        def runner(command, *, workdir):
            events.append(("run", list(command)))
            return RunResult(0, "done", "ses_saved")

        with tempfile.TemporaryDirectory() as directory:
            state_path = Path(directory) / "state.json"
            state = RecoveryState(
                workdir=directory,
                prompt="initial",
                resume_prompt="continue",
                session_id="ses_saved",
                reset_at=(NOW + timedelta(hours=1)).timestamp(),
                attempts=1,
                status="waiting",
            )
            code = recovery_loop(
                state,
                state_path=state_path,
                kimi_binary="kimi",
                extra_args=(),
                max_resumes=2,
                fallback_wait_seconds=60,
                buffer_seconds=5,
                runner=runner,
                sleeper=sleeper,
                session_finder=lambda _: None,
                now=lambda: NOW,
            )

        self.assertEqual(code, 0)
        self.assertEqual(events[0][0], "wait")
        self.assertEqual(events[1][0], "run")

    def test_limit_without_output_hint_uses_local_session_index(self):
        results = iter(
            [
                RunResult(1, "403 You've reached your usage limit", None),
                RunResult(0, "done", None),
            ]
        )
        commands = []

        def runner(command, *, workdir):
            commands.append(list(command))
            return next(results)

        with tempfile.TemporaryDirectory() as directory:
            code = recovery_loop(
                RecoveryState(directory, "initial", "resume"),
                state_path=Path(directory) / "state.json",
                kimi_binary="kimi",
                extra_args=(),
                max_resumes=1,
                fallback_wait_seconds=60,
                buffer_seconds=0,
                runner=runner,
                sleeper=lambda *args, **kwargs: None,
                session_finder=lambda _: "session_from_index",
                now=lambda: NOW,
            )
        self.assertEqual(code, 0)
        self.assertEqual(commands[1][0:3], ["kimi", "--session", "session_from_index"])


class CliStateTests(unittest.TestCase):
    def test_interrupt_during_wait_preserves_resumable_status(self):
        def interrupted_wait(state, **kwargs):
            state.status = "overload_waiting"
            state.reset_at = (NOW + timedelta(minutes=1)).timestamp()
            state.save(kwargs["state_path"])
            raise KeyboardInterrupt

        with tempfile.TemporaryDirectory() as directory:
            state_path = Path(directory) / "state.json"
            with patch("kimi_auto_resume.cli.shutil.which", return_value="/bin/kimi"), patch(
                "kimi_auto_resume.cli.recovery_loop", side_effect=interrupted_wait
            ):
                code = cli_main(
                    [
                        "task",
                        "--workdir",
                        directory,
                        "--state-file",
                        str(state_path),
                    ]
                )
            saved = json.loads(state_path.read_text())

        self.assertEqual(code, 130)
        self.assertEqual(saved["status"], "overload_waiting")


if __name__ == "__main__":
    unittest.main()
