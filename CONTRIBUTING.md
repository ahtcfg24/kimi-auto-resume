# Contributing

Thanks for helping improve `kimi-auto-resume`. Small bug fixes, clearer error
messages, portability improvements, tests, and documentation updates are all
welcome.

## Before you start

- Search existing issues and pull requests before opening a duplicate.
- Open an issue before a large behavioral or architectural change so the scope
  can be agreed on early.
- Never post credentials, private Kimi sessions, or private repository content.
- Keep the project boundaries intact: this tool waits for legitimate resets; it
  does not bypass quotas, rotate accounts, or weaken Kimi's permission controls.

## Development setup

Clone your fork, then create an isolated environment:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -e '.[dev]'
```

Run the same lint, test, and package checks used by CI:

```sh
./scripts/check.sh
```

To use another interpreter, set `PYTHON_BIN`:

```sh
PYTHON_BIN=.venv/bin/python ./scripts/check.sh
```

## Making a change

1. Create a focused branch from `main`.
2. Add or update tests for behavior changes.
3. Update both `README.md` and `README.zh-CN.md` when user-facing instructions
   change.
4. Add an entry under `Unreleased` in `CHANGELOG.md` for notable changes.
5. Run `./scripts/check.sh` before opening a pull request.

Keep commits focused and write commit messages that explain the outcome. Pull
requests should describe the user impact and list the validation performed.

## Testing shell integration safely

Do not point development tests at your real shell startup file. Pass a temporary
`rc_path` to the shell integration helpers, as the existing tests do. Do not add
fixtures containing real home paths, tokens, Kimi session IDs, or recovery state.

By contributing, you agree that your contributions will be licensed under the
project's MIT License. Please follow the [Code of Conduct](CODE_OF_CONDUCT.md).

## Maintainer release checklist

1. Update `__version__` and move the relevant changelog entries from
   `Unreleased` into a dated version section.
2. Run `./scripts/check.sh` and merge the release change into `main`.
3. Publish a GitHub release whose tag exactly matches `v<version>`, for example:

   ```sh
   gh release create v0.4.0 --target main --generate-notes
   ```

The release workflow verifies that the tag and package version match, builds the
source and wheel distributions, checks their metadata, and attaches both files
to the GitHub release. PyPI publishing is intentionally not automated until the
project has a dedicated trusted-publishing configuration.
