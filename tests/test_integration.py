from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class IntegrationTest(unittest.TestCase):
    def test_full_limit_wait_resume_cycle(self):
        root = Path(__file__).resolve().parents[1]
        fake = root / "tests" / "fake_kimi.py"
        with tempfile.TemporaryDirectory() as directory:
            temporary = Path(directory)
            env = os.environ.copy()
            env["PYTHONPATH"] = str(root / "src")
            env["FAKE_KIMI_COUNTER"] = str(temporary / "counter")
            env["FAKE_KIMI_CALLS"] = str(temporary / "calls.jsonl")
            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "kimi_auto_resume.cli",
                    "finish the task",
                    "--workdir",
                    directory,
                    "--kimi-binary",
                    str(fake),
                    "--buffer",
                    "0",
                ],
                env=env,
                text=True,
                capture_output=True,
                timeout=10,
            )
            calls = [
                json.loads(line)
                for line in (temporary / "calls.jsonl").read_text().splitlines()
            ]
            state = json.loads(
                (temporary / ".kimi-auto-resume" / "state.json").read_text()
            )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0], ["--prompt", "finish the task"])
        self.assertEqual(calls[1][0:2], ["--session", "ses_integration"])
        self.assertEqual(state["status"], "completed")

    def test_transparent_kimi_prompt_uses_recovery_loop(self):
        root = Path(__file__).resolve().parents[1]
        fake = root / "tests" / "fake_kimi.py"
        with tempfile.TemporaryDirectory() as directory:
            temporary = Path(directory)
            env = os.environ.copy()
            env["PYTHONPATH"] = str(root / "src")
            env["KIMI_AUTO_RESUME_REAL_BINARY"] = str(fake)
            env["KIMI_AUTO_RESUME_BUFFER_SECONDS"] = "0"
            env["FAKE_KIMI_COUNTER"] = str(temporary / "counter")
            env["FAKE_KIMI_CALLS"] = str(temporary / "calls.jsonl")
            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "kimi_auto_resume.transparent",
                    "--prompt",
                    "finish transparently",
                ],
                cwd=directory,
                env=env,
                text=True,
                capture_output=True,
                timeout=10,
            )
            calls = [
                json.loads(line)
                for line in (temporary / "calls.jsonl").read_text().splitlines()
            ]

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls[0], ["--prompt", "finish transparently"])
        self.assertEqual(calls[1][0:2], ["--session", "ses_integration"])


if __name__ == "__main__":
    unittest.main()
