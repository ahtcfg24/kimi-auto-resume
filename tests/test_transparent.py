from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from kimi_auto_resume.shell_integration import (
    END_MARKER,
    START_MARKER,
    install_shell_integration,
    uninstall_shell_integration,
)
from kimi_auto_resume.transparent import (
    _monitor,
    _prompt_invocation,
    find_real_kimi,
    should_monitor,
)


class ShellIntegrationTests(unittest.TestCase):
    def test_install_is_idempotent_and_uninstall_preserves_existing_rc(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            rc_path = root / ".zshrc"
            launcher = root / "kimi-auto-resume-kimi"
            real_kimi = root / "kimi"
            launcher.write_text("launcher")
            real_kimi.write_text("kimi")
            rc_path.write_text("export BEFORE=1\n")

            install_shell_integration(
                rc_path=rc_path,
                launcher=str(launcher),
                real_kimi=str(real_kimi),
            )
            install_shell_integration(
                rc_path=rc_path,
                launcher=str(launcher),
                real_kimi=str(real_kimi),
            )
            installed = rc_path.read_text()
            removed_path, removed = uninstall_shell_integration(rc_path=rc_path)

            self.assertEqual(installed.count(START_MARKER), 1)
            self.assertEqual(installed.count(END_MARKER), 1)
            self.assertIn("kimi()", installed)
            self.assertIn(str(real_kimi), installed)
            self.assertTrue(removed)
            self.assertEqual(removed_path, rc_path)
            self.assertEqual(rc_path.read_text(), "export BEFORE=1\n")


class TransparentLauncherTests(unittest.TestCase):
    def test_configured_real_binary_wins(self):
        with tempfile.TemporaryDirectory() as directory:
            real_kimi = Path(directory) / "kimi"
            real_kimi.write_text("binary")
            self.assertEqual(
                find_real_kimi({"KIMI_AUTO_RESUME_REAL_BINARY": str(real_kimi)}),
                str(real_kimi.resolve()),
            )

    def test_routes_interactive_and_passthrough_commands(self):
        self.assertTrue(should_monitor([]))
        self.assertTrue(should_monitor(["--session", "ses_123"]))
        self.assertFalse(should_monitor(["doctor"]))
        self.assertFalse(should_monitor(["--help"]))

    def test_extracts_prompt_session_and_preserves_extra_arguments(self):
        self.assertEqual(
            _prompt_invocation(
                ["--session=ses_123", "--model", "kimi-code", "--prompt=finish"]
            ),
            ("finish", "ses_123", ["--model", "kimi-code"]),
        )
        self.assertEqual(
            _prompt_invocation(["-S", "ses_2", "-p", "continue"]),
            ("continue", "ses_2", []),
        )
        self.assertIsNone(_prompt_invocation([]))

    def test_monitor_submits_resume_after_usage_wait(self):
        class Child:
            alive = True

            def poll(self):
                return None if self.alive else 0

        child = Child()

        def send_resume(pane, process):
            child.alive = False
            return True

        with patch(
            "kimi_auto_resume.transparent._capture_pane",
            return_value="Kimi usage limit reached; retry after 1s",
        ), patch(
            "kimi_auto_resume.transparent._wait_while_alive", return_value=True
        ) as wait, patch(
            "kimi_auto_resume.transparent._safe_send_continue",
            side_effect=send_resume,
        ) as send, patch("kimi_auto_resume.transparent._log"), patch(
            "kimi_auto_resume.transparent.time.sleep"
        ):
            _monitor("%1", child)  # type: ignore[arg-type]

        wait.assert_called_once()
        send.assert_called_once_with("%1", child)


if __name__ == "__main__":
    unittest.main()
