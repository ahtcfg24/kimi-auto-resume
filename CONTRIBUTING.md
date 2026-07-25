# Contributing

Thanks for helping improve `kimi-auto-resume`.

## Development setup

```sh
python3 -m venv .venv
.venv/bin/pip install -e .
```

## Before opening a pull request

Run the full test suite:

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

Keep changes focused, add tests for behavior changes, and update both
`README.md` and `README.zh-CN.md` when user-facing instructions change.

By contributing, you agree that your contributions will be licensed under the
project's MIT License.
