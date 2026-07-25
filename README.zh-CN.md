# kimi-auto-resume

[English](README.md) | **简体中文**

[![Tests](https://github.com/ahtcfg24/kimi-auto-resume/actions/workflows/tests.yml/badge.svg)](https://github.com/ahtcfg24/kimi-auto-resume/actions/workflows/tests.yml)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-blue)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

> Kimi 写到一半没额度了？不用守着重试。让它到时间后自动回来，继续原来的会话。

## 它解决什么问题？

长任务最怕遇到这种情况：

```text
Kimi 正在工作 → 额度用完 / 触发限制 → 任务停住 → 你忘了回来继续
```

`kimi-auto-resume` 会替你守着：

```text
Kimi 正在工作 → 检测到限制 → 等待额度恢复 → 继续同一个会话 → 完成任务
```

你只需要像平时一样描述任务。它会记住会话和恢复状态；即使这个工具在等待时被关闭，
也可以重新启动并接着等。

## 30 秒安装

需要 Python 3.10+，并且已经安装、登录了
[Kimi Code](https://github.com/MoonshotAI/kimi-code)。

安装了 `pipx` 的话，复制粘贴这一行即可：

```sh
pipx install git+https://github.com/ahtcfg24/kimi-auto-resume.git
```

然后确认安装成功：

```sh
kimi-auto-resume --version
```

也可以先克隆项目，再从项目目录安装：

```sh
python3 -m pip install .
```

## 让 Agent 帮你安装

把下面这段话直接发给 Codex、Claude Code、Kimi Code 或其他能操作终端的 Agent：

> 请在这个项目中安装 kimi-auto-resume。先确认 Python 版本不低于 3.10，
> 再确认 Kimi Code 已安装并完成登录，然后安装当前项目。安装后运行
> `kimi-auto-resume --version` 和 `kimi-auto-resume --help` 验证。
> 不要修改我的系统 Python；如果直接安装不可用，请创建独立虚拟环境或使用 pipx，
> 并确保我在新终端里也能直接运行 `kimi-auto-resume`。最后告诉我安装位置和验证结果。

## 开始使用

进入你想让 Kimi 工作的项目目录，然后运行：

```sh
kimi-auto-resume "实现这个功能，运行测试，并验证结果。"
```

接下来不用一直盯着。没有触发额度限制时，它和普通 Kimi 任务一样运行；触发限制后，
它会读取恢复时间、等待，然后继续**同一个 Kimi 会话**。

## 常用操作

继续一个已知的 Kimi 会话：

```sh
kimi-auto-resume --session 01KIMI_SESSION_ID "读取现有状态，完成剩余任务。"
```

如果这个会话已经触发额度限制，也可以直接运行上面的命令。工具会先尝试恢复会话；
如果额度仍未恢复，就自动读取 Kimi 提示的恢复时间，等待到期后继续**同一个会话**：

```text
进入指定会话 → 仍受限 → 等待额度恢复 → 自动继续同一会话
```

等待期间会把状态保存到 `.kimi-auto-resume/state.json`。即使关闭了工具，之后也能继续：

```sh
kimi-auto-resume --resume-state
```

如果 Kimi 没有提供恢复时间，默认等待 5 小时。已知需要等待 7 天时，可以运行：

```sh
kimi-auto-resume \
  --session 01KIMI_SESSION_ID \
  --fallback-wait 604800 \
  "读取现有状态，完成剩余任务。"
```

使用自己的恢复提示词：

```sh
kimi-auto-resume \
  --resume-prompt "读取 HANDOFF.md，只继续尚未完成的步骤。" \
  "完成迁移，并在任何长时间等待前编写 HANDOFF.md。"
```

指定 Kimi 模型：

```sh
kimi-auto-resume \
  --kimi-arg=-m \
  --kimi-arg=kimi-code/kimi-for-coding \
  "完成任务。"
```

恢复状态默认保存在当前项目中：

```text
.kimi-auto-resume/state.json
```

## 它不会做什么

- 不会绕过额度限制，而是等到额度恢复。
- 不会轮换账号。
- 不会上传或转发你的凭据。
- 不会偷偷添加 `--yolo`。

Kimi 的非交互模式会使用 `auto` 权限，允许工具无人值守地执行。请只在有版本控制、
没有生产凭据的可信项目中使用，并给出范围清楚的任务描述。

如果 Kimi 的 403 消息没有给出恢复时间，可以通过 `--fallback-wait` 自行调整等待秒数。

```sh
kimi-auto-resume --fallback-wait 604800 "完成任务。"
```

上例会在无法识别恢复时间时等待 7 天。

## 开发与测试

```sh
python3 -m venv .venv
.venv/bin/pip install -e .
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

集成测试会模拟完整流程：初始任务 → 额度限制 → 等待 → 恢复同一会话 → 完成。

## 许可证

MIT。引用的上游项目见 [NOTICE](NOTICE)，本项目未包含任何上游源文件。
欢迎阅读[贡献指南](CONTRIBUTING.md)参与改进；安全问题请参阅[安全政策](SECURITY.md)。
