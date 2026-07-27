# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and releases use
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- Contributor check script for lint, tests, and distribution validation.
- Structured issue forms, pull request guidance, dependency updates, and release
  artifact automation.
- Project support, governance, and release documentation.

## [0.3.0] - 2026-07-27

### Added

- Transparent global `kimi` shell integration for zsh and bash.
- Interactive tmux monitoring and automatic continuation after usage resets.
- Dedicated transient API-error retry handling with backoff, jitter, and a
  cumulative wait limit.

### Changed

- Successful Kimi exits are authoritative, preventing completed reports that
  mention historical quota errors from being retried.

## [0.1.0] - 2026-07-25

### Added

- Initial Kimi Code quota detection, reset-time parsing, waiting, and resume loop.

[Unreleased]: https://github.com/ahtcfg24/kimi-auto-resume/compare/daf8831...HEAD
[0.3.0]: https://github.com/ahtcfg24/kimi-auto-resume/commit/daf8831
[0.1.0]: https://github.com/ahtcfg24/kimi-auto-resume/commit/8c15282
