# kimi-auto-resume

**English** | [简体中文](README.zh-CN.md)

[![Tests](https://github.com/ahtcfg24/kimi-auto-resume/actions/workflows/tests.yml/badge.svg)](https://github.com/ahtcfg24/kimi-auto-resume/actions/workflows/tests.yml)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-blue)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

[Install](#install-in-30-seconds) · [Usage](#start-using-it) ·
[Troubleshooting](#troubleshooting) · [Contributing](CONTRIBUTING.md) ·
[Changelog](CHANGELOG.md)

> Kimi ran out of quota halfway through a task? Let it come back automatically and continue the same session.

## What problem does it solve?

Long-running tasks often end like this:

```text
Kimi is working → quota/rate limit → task stops → you forget to resume it
```

`kimi-auto-resume` keeps watch for you:

```text
Kimi is working → limit detected → wait for reset → resume the same session → done
```

Describe the task as usual. The wrapper remembers the session and recovery state,
and can even continue waiting after the wrapper itself is restarted.

It treats two failure classes differently:

- Subscription limits wait until Kimi's advertised reset time.
- Terminal API overloads (`429/500/502/503/504/529`) retry with exponential
  backoff, jitter, and a two-hour cumulative wait cap.

## Install in 30 seconds

You need Python 3.10+, `tmux`, and a current, authenticated
[Kimi Code](https://github.com/MoonshotAI/kimi-code) installation. On macOS,
install tmux with `brew install tmux`; on Debian/Ubuntu, use `sudo apt install tmux`.
Transparent shell integration currently supports zsh and bash on macOS and Linux.
Native Windows shells are not yet supported.

If you have `pipx`, copy and paste this line. It installs the package and enables
the normal `kimi` command globally:

```sh
pipx install git+https://github.com/ahtcfg24/kimi-auto-resume.git && \
  kimi-auto-resume install
```

Open a new terminal, then verify the installation:

```sh
type kimi
kimi --version
```

Alternatively, clone the repository and install it from the project directory:

```sh
python3 -m pip install . && kimi-auto-resume install
```

## Let an Agent install it

Paste this into Codex, Claude Code, Kimi Code, or another terminal-capable Agent:

> Install kimi-auto-resume from this project. First confirm Python is version 3.10
> or newer and that Kimi Code is installed and authenticated. Install the current
> project, then verify it with `kimi-auto-resume --version` and
> `kimi-auto-resume --help`. Run `kimi-auto-resume install` to enable transparent
> global integration, open a fresh shell, and verify `type kimi` and `kimi --version`.
> Confirm tmux is installed first. Do not modify my system Python. If a direct install is
> unavailable, use pipx or an isolated virtual environment, and make sure
> the normal `kimi` command works in a new terminal. Tell me the install location and the
> verification results when finished.

## Start using it

Open any project and start Kimi exactly as usual:

```sh
kimi
```

That is it. There is no per-project setup and no special task command. Interactive
Kimi runs inside a transparent tmux session so they survive terminal disconnects.
When a limit is hit, the monitor reads the reset time, waits, verifies that Kimi is
still the foreground process, and submits a continuation message.

Prompt mode is transparent too:

```sh
kimi --prompt "Implement the feature, run tests, and verify the result."
```

Kimi management commands such as `kimi login`, `kimi doctor`, `kimi web`, exports,
and upgrades pass directly to the real Kimi executable.

Transparent interactive recovery requires `tmux`. If it is unavailable, Kimi still
starts normally and prints a warning, but that interactive session is not monitored.
Monitor events are appended to `~/.kimi-auto-resume/monitor.log`.

## Common commands

Resume a known Kimi session:

```sh
kimi --session 01KIMI_SESSION_ID
```

You can run this even if the session has already hit its usage limit. The tool
monitors the resumed session; if it is still limited, it reads Kimi's reset time,
waits, and automatically continues the **same session**:

```text
Open session → still limited → wait for reset → continue the same session
```

For scripted prompt mode, recovery state is saved in `.kimi-auto-resume/state.json`.
If the wrapper is stopped while waiting, you can continue later:

```sh
kimi-auto-resume --resume-state
```

Disable transparent mode without uninstalling the Python package:

```sh
kimi-auto-resume uninstall
```

Upgrade an installation created with `pipx`, then refresh the generated shell
integration so it points at the current executable:

```sh
pipx upgrade kimi-auto-resume
kimi-auto-resume install
```

To remove everything, first run `kimi-auto-resume uninstall`, then uninstall the
package with the same tool you used to install it.

If Kimi does not provide a reset time, the default wait is five hours. If you
know the reset takes seven days, run:

```sh
kimi-auto-resume \
  --session 01KIMI_SESSION_ID \
  --fallback-wait 604800 \
  "Read the state and finish the remaining task."
```

Tune transient API-error recovery when needed:

```sh
kimi-auto-resume \
  --overload-backoff 15,30,60,120 \
  --overload-steady-wait 180 \
  --overload-jitter 10 \
  --max-overload-wait 3600 \
  "Finish the task."
```

Detection is restricted to terminal error shapes near the end of failed Kimi
output. A bare status number in code, such as `res.status(503)`, is not retried.

Use a custom recovery prompt:

```sh
kimi-auto-resume \
  --resume-prompt "Read HANDOFF.md and continue only the unfinished steps." \
  "Complete the migration and write HANDOFF.md before any long wait."
```

Choose a Kimi model:

```sh
kimi-auto-resume \
  --kimi-arg=-m \
  --kimi-arg=kimi-code/kimi-for-coding \
  "Finish the task."
```

Non-interactive recovery state is stored inside the current project by default:

```text
.kimi-auto-resume/state.json
```

## What it does not do

- It does not bypass limits; it waits for the quota to reset.
- It does not rotate accounts.
- It does not upload or forward credentials.
- It never adds `--yolo`.

Kimi's non-interactive mode uses `auto` permissions, which allow unattended tool
execution. Only use it in a trusted, version-controlled project without production
credentials, and keep your task prompt narrowly scoped.

If Kimi returns a 403 without a reset time, you can change the fallback wait in seconds
with `--fallback-wait`:

```sh
kimi-auto-resume --fallback-wait 604800 "Finish the task."
```

The example above waits seven days when no reset time can be detected.

## Troubleshooting

- `type kimi` should report a shell function after installation. If it does not,
  open a new terminal or source the file printed by `kimi-auto-resume install`.
- Run `kimi doctor` to verify the underlying Kimi Code installation and login.
- Run `tmux -V` if interactive sessions start without monitoring.
- Inspect `~/.kimi-auto-resume/monitor.log` for sanitized monitor events. Never
  post credentials, prompts, private paths, or session content in an issue.
- Re-running `kimi-auto-resume install` is safe; it replaces only the marked
  integration block. `kimi-auto-resume uninstall` removes that block.

For more help, see [SUPPORT.md](SUPPORT.md).

## Development and tests

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
PYTHON_BIN=.venv/bin/python ./scripts/check.sh
```

The contributor check runs linting, the full test suite, and wheel/source-package
validation. Tests cover quota recovery, exact-session resume, restart-safe waits,
timezone-aware reset parsing, overload backoff/jitter, and false-positive guards.

See [CONTRIBUTING.md](CONTRIBUTING.md) before opening a pull request. Community
participation follows the [Code of Conduct](CODE_OF_CONDUCT.md), notable changes
are tracked in [CHANGELOG.md](CHANGELOG.md), and security reports follow
[SECURITY.md](SECURITY.md).

## License

MIT. See [NOTICE](NOTICE) for upstream references. No upstream source file is vendored.
Contributions are welcome—see [CONTRIBUTING.md](CONTRIBUTING.md). For security
reports, see [SECURITY.md](SECURITY.md).
