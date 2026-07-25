# kimi-auto-resume

**English** | [简体中文](README.zh-CN.md)

[![Tests](https://github.com/ahtcfg24/kimi-auto-resume/actions/workflows/tests.yml/badge.svg)](https://github.com/ahtcfg24/kimi-auto-resume/actions/workflows/tests.yml)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-blue)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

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

## Install in 30 seconds

You need Python 3.10+ and a current, authenticated
[Kimi Code](https://github.com/MoonshotAI/kimi-code) installation.

If you have `pipx`, copy and paste this line:

```sh
pipx install git+https://github.com/ahtcfg24/kimi-auto-resume.git
```

Then verify the installation:

```sh
kimi-auto-resume --version
```

Alternatively, clone the repository and install it from the project directory:

```sh
python3 -m pip install .
```

## Let an Agent install it

Paste this into Codex, Claude Code, Kimi Code, or another terminal-capable Agent:

> Install kimi-auto-resume from this project. First confirm Python is version 3.10
> or newer and that Kimi Code is installed and authenticated. Install the current
> project, then verify it with `kimi-auto-resume --version` and
> `kimi-auto-resume --help`. Do not modify my system Python. If a direct install is
> unavailable, use pipx or an isolated virtual environment, and make sure
> `kimi-auto-resume` works in a new terminal. Tell me the install location and the
> verification results when finished.

## Start using it

Open the project where you want Kimi to work, then run:

```sh
kimi-auto-resume "Implement the feature, run tests, and verify the result."
```

That is it. Without a limit, it behaves like a normal Kimi task. When a limit is
hit, it reads the reset time, waits, and resumes the **same Kimi session**.

## Common commands

Resume a known Kimi session:

```sh
kimi-auto-resume --session 01KIMI_SESSION_ID "Read the state and finish the remaining task."
```

You can run this even if the session has already hit its usage limit. The tool
tries the session first; if it is still limited, it reads Kimi's reset time,
waits, and automatically continues the **same session**:

```text
Open session → still limited → wait for reset → continue the same session
```

While waiting, it saves its state in `.kimi-auto-resume/state.json`. If the tool
is stopped, you can continue later:

```sh
kimi-auto-resume --resume-state
```

If Kimi does not provide a reset time, the default wait is five hours. If you
know the reset takes seven days, run:

```sh
kimi-auto-resume \
  --session 01KIMI_SESSION_ID \
  --fallback-wait 604800 \
  "Read the state and finish the remaining task."
```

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

Recovery state is stored inside the current project by default:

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

## Development and tests

```sh
python3 -m venv .venv
.venv/bin/pip install -e .
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

The integration test simulates the full cycle: initial task → limit → wait → exact-session resume → completion.

## License

MIT. See [NOTICE](NOTICE) for upstream references. No upstream source file is vendored.
Contributions are welcome—see [CONTRIBUTING.md](CONTRIBUTING.md). For security
reports, see [SECURITY.md](SECURITY.md).
