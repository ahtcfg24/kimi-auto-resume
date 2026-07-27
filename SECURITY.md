# Security Policy

## Supported versions

Security fixes are provided for the latest release. Users running a Git commit
should update to the latest `main` before reporting an issue that may already be
fixed.

| Version | Supported |
| --- | --- |
| Latest release | Yes |
| Older releases | No |

## Reporting a vulnerability

Please use [GitHub private vulnerability reporting](https://github.com/ahtcfg24/kimi-auto-resume/security/advisories/new).
Do not open a public issue for a vulnerability that could expose credentials,
private sessions, repository content, or allow unintended command execution.

Include the affected version, operating system, reproduction steps, impact, and
any suggested mitigation. Replace real credentials, paths, prompts, session IDs,
and private output with clearly marked placeholders.

You should receive an acknowledgement within seven days. Maintainers will assess
the report, coordinate a fix and disclosure timeline where appropriate, and
credit reporters who wish to be named.

## Security model

`kimi-auto-resume` launches the locally installed Kimi Code CLI. Non-interactive
prompt recovery uses Kimi's `auto` permission mode, while transparent interactive
mode can submit a continuation message to a verified Kimi tmux pane. Only use it
in trusted, version-controlled directories without production credentials.

The project does not transmit credentials itself, but the child Kimi process
inherits the caller's environment. Review your environment and Kimi configuration
before unattended use.
