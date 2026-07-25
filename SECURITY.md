# Security Policy

## Reporting a vulnerability

Please do not open a public issue for a vulnerability that could expose user
credentials or allow unintended command execution. Instead, use GitHub's
private vulnerability reporting feature on this repository.

Include the affected version, reproduction steps, impact, and any suggested
mitigation. Please avoid including real credentials, private Kimi sessions, or
private repository content in a report.

## Scope

`kimi-auto-resume` launches the locally installed Kimi Code CLI in unattended
`auto` permission mode. Only run it in trusted, version-controlled directories
without production credentials.
