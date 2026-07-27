from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path


START_MARKER = "# >>> kimi-auto-resume >>>"
END_MARKER = "# <<< kimi-auto-resume <<<"


def default_rc_path(env: dict[str, str] | None = None) -> Path:
    env = env or os.environ
    shell = Path(env.get("SHELL", "")).name
    home = Path(env.get("HOME", Path.home()))
    if shell == "zsh":
        return Path(env.get("ZDOTDIR", home)) / ".zshrc"
    if shell == "bash":
        return home / ".bashrc"
    raise RuntimeError("Only zsh and bash shell integration is currently supported.")


def _without_existing_block(content: str) -> str:
    start = content.find(START_MARKER)
    if start < 0:
        return content
    end = content.find(END_MARKER, start)
    if end < 0:
        raise RuntimeError("Found an incomplete kimi-auto-resume shell block.")
    end += len(END_MARKER)
    if end < len(content) and content[end] == "\n":
        end += 1
    return content[:start].rstrip("\n") + "\n" + content[end:].lstrip("\n")


def build_shell_block(launcher: str, real_kimi: str) -> str:
    # Paths cannot contain a single quote in the shell block. Rejecting that rare
    # case is safer than generating an rc fragment with fragile nested escaping.
    if "'" in launcher or "'" in real_kimi:
        raise RuntimeError("Shell integration paths cannot contain a single quote.")
    return f"""{START_MARKER}
unalias kimi 2>/dev/null || true
kimi() {{
  if [ "${{KIMI_AUTO_RESUME_ACTIVE:-}}" = "1" ]; then
    command '{real_kimi}' "$@"
    return $?
  fi
  KIMI_AUTO_RESUME_ACTIVE=1 \\
    KIMI_AUTO_RESUME_REAL_BINARY='{real_kimi}' \\
    command '{launcher}' "$@"
}}
{END_MARKER}
"""


def install_shell_integration(
    *,
    rc_path: Path | None = None,
    launcher: str | None = None,
    real_kimi: str | None = None,
) -> Path:
    rc_path = rc_path or default_rc_path()
    if rc_path.is_symlink():
        rc_path = rc_path.resolve()
    if launcher is None:
        launcher = shutil.which("kimi-auto-resume-kimi")
        sibling = Path(sys.argv[0]).resolve().with_name("kimi-auto-resume-kimi")
        if launcher is None and sibling.is_file() and os.access(sibling, os.X_OK):
            launcher = str(sibling)
    real_kimi = real_kimi or shutil.which("kimi")
    if launcher is None:
        raise RuntimeError("kimi-auto-resume-kimi launcher was not found on PATH.")
    if real_kimi is None:
        raise RuntimeError("Kimi Code executable was not found on PATH.")
    if Path(real_kimi).resolve() == Path(launcher).resolve():
        raise RuntimeError("Could not distinguish the real Kimi executable from the wrapper.")

    original = rc_path.read_text(encoding="utf-8") if rc_path.exists() else ""
    cleaned = _without_existing_block(original)
    updated = cleaned.rstrip("\n")
    if updated:
        updated += "\n\n"
    updated += build_shell_block(str(Path(launcher).resolve()), str(Path(real_kimi).resolve()))
    rc_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = rc_path.with_suffix(rc_path.suffix + ".kimi-auto-resume.tmp")
    temporary.write_text(updated, encoding="utf-8")
    if rc_path.exists():
        temporary.chmod(rc_path.stat().st_mode)
    os.replace(temporary, rc_path)
    return rc_path


def uninstall_shell_integration(*, rc_path: Path | None = None) -> tuple[Path, bool]:
    rc_path = rc_path or default_rc_path()
    if rc_path.is_symlink():
        rc_path = rc_path.resolve()
    if not rc_path.exists():
        return rc_path, False
    original = rc_path.read_text(encoding="utf-8")
    cleaned = _without_existing_block(original)
    if cleaned == original:
        return rc_path, False
    temporary = rc_path.with_suffix(rc_path.suffix + ".kimi-auto-resume.tmp")
    temporary.write_text(cleaned.rstrip("\n") + "\n", encoding="utf-8")
    temporary.chmod(rc_path.stat().st_mode)
    os.replace(temporary, rc_path)
    return rc_path, True
