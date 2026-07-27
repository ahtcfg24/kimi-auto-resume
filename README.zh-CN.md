# kimi-auto-resume

[English](README.md) | **简体中文**

[![Tests](https://github.com/ahtcfg24/kimi-auto-resume/actions/workflows/tests.yml/badge.svg)](https://github.com/ahtcfg24/kimi-auto-resume/actions/workflows/tests.yml)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-blue)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

[安装](#30-秒安装) · [使用](#开始使用) · [故障排查](#故障排查) ·
[参与贡献](CONTRIBUTING.md) · [更新记录](CHANGELOG.md)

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

它会区分两类故障：

- 订阅额度耗尽：等到 Kimi 提示的恢复时间。
- 终止态 API 过载（`429/500/502/503/504/529`）：使用指数退避、随机抖动和
  两小时累计等待上限进行短间隔重试。

## 30 秒安装

需要 Python 3.10+、`tmux`，并且已经安装、登录了
[Kimi Code](https://github.com/MoonshotAI/kimi-code)。macOS 可运行 `brew install tmux`，
Debian/Ubuntu 可运行 `sudo apt install tmux`。
透明 shell 集成目前支持 macOS 和 Linux 上的 zsh、bash，暂不支持原生 Windows shell。

安装了 `pipx` 的话，复制粘贴这一行即可。它会安装软件包，并全局启用普通的
`kimi` 命令：

```sh
pipx install git+https://github.com/ahtcfg24/kimi-auto-resume.git && \
  kimi-auto-resume install
```

打开一个新终端，然后确认安装成功：

```sh
type kimi
kimi --version
```

也可以先克隆项目，再从项目目录安装：

```sh
python3 -m pip install . && kimi-auto-resume install
```

## 让 Agent 帮你安装

把下面这段话直接发给 Codex、Claude Code、Kimi Code 或其他能操作终端的 Agent：

> 请在这个项目中安装 kimi-auto-resume。先确认 Python 版本不低于 3.10，
> 再确认 Kimi Code 已安装并完成登录，然后安装当前项目。安装后运行
> `kimi-auto-resume --version` 和 `kimi-auto-resume --help` 验证。
> 运行 `kimi-auto-resume install` 全局启用透明集成，打开新 shell 后验证 `type kimi`
> 和 `kimi --version`。先确认 tmux 已安装。不要修改我的系统 Python；如果直接安装
> 不可用，请创建独立虚拟环境或使用 pipx，并确保我在新终端里能直接运行普通的
> `kimi`。最后告诉我安装位置和验证结果。

## 开始使用

进入任意项目，像平时一样启动 Kimi：

```sh
kimi
```

无需逐项目设置，也不需要特殊的任务命令。交互式 Kimi 会透明运行在 tmux 会话中，
断开终端后仍能继续存在。触发限制后，监控器会解析恢复时间、等待、确认前台进程仍是
Kimi，然后自动提交继续任务的消息。

Prompt 模式也会透明恢复：

```sh
kimi --prompt "实现这个功能，运行测试，并验证结果。"
```

`kimi login`、`kimi doctor`、`kimi web`、导出和升级等管理命令会直接交给真正的
Kimi 可执行文件，不改变原有行为。

交互式透明恢复需要 `tmux`。没有安装 tmux 时，Kimi 仍会正常启动并显示一条警告，
但该交互会话不会被自动监控。监控事件会追加到
`~/.kimi-auto-resume/monitor.log`。

## 常用操作

继续一个已知的 Kimi 会话：

```sh
kimi --session 01KIMI_SESSION_ID
```

如果这个会话已经触发额度限制，也可以直接运行上面的命令。工具会先尝试恢复会话；
如果额度仍未恢复，就自动读取 Kimi 提示的恢复时间，等待到期后继续**同一个会话**：

```text
进入指定会话 → 仍受限 → 等待额度恢复 → 自动继续同一会话
```

脚本化 prompt 模式会把恢复状态保存在 `.kimi-auto-resume/state.json`。如果等待期间关闭了
包装器，之后可以继续：

```sh
kimi-auto-resume --resume-state
```

不卸载 Python 软件包，只关闭透明模式：

```sh
kimi-auto-resume uninstall
```

如果最初使用 `pipx` 安装，可以这样升级，并刷新生成的 shell 集成，使其指向最新的
可执行文件：

```sh
pipx upgrade kimi-auto-resume
kimi-auto-resume install
```

需要彻底移除时，先运行 `kimi-auto-resume uninstall`，再使用安装时的包管理工具卸载
Python 软件包。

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

非交互恢复状态默认保存在当前项目中：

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

需要时可以调整 API 过载恢复参数：

```sh
kimi-auto-resume \
  --overload-backoff 15,30,60,120 \
  --overload-steady-wait 180 \
  --overload-jitter 10 \
  --max-overload-wait 3600 \
  "完成任务。"
```

过载检测只匹配 Kimi 失败输出末尾的终止态错误格式。代码里的普通状态码（例如
`res.status(503)`）不会触发重试。

## 故障排查

- 安装完成后，`type kimi` 应显示它是一个 shell function；否则请打开新终端，或
  source `kimi-auto-resume install` 输出的配置文件。
- 运行 `kimi doctor` 检查底层 Kimi Code 的安装和登录状态。
- 如果交互会话启动后没有监控，运行 `tmux -V` 确认 tmux 可用。
- 可查看 `~/.kimi-auto-resume/monitor.log` 中的监控事件。提交 Issue 前务必删除凭据、
  提示词、私人路径和会话内容。
- 重复运行 `kimi-auto-resume install` 是安全的，只会替换带标记的集成区块；
  `kimi-auto-resume uninstall` 只删除该区块。

更多帮助请参阅 [SUPPORT.md](SUPPORT.md)。

## 开发与测试

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
PYTHON_BIN=.venv/bin/python ./scripts/check.sh
```

贡献者检查会运行代码规范检查、完整测试，以及 wheel/源码包校验。测试覆盖额度恢复、
精确会话续接、重启后继续等待、带时区的恢复时间解析、过载退避与抖动，以及误触发防护。

提交 Pull Request 前请阅读 [CONTRIBUTING.md](CONTRIBUTING.md)。社区参与遵循
[行为准则](CODE_OF_CONDUCT.md)，重要变化记录在 [CHANGELOG.md](CHANGELOG.md)，安全问题
请按 [SECURITY.md](SECURITY.md) 私下报告。

## 许可证

MIT。引用的上游项目见 [NOTICE](NOTICE)，本项目未包含任何上游源文件。
欢迎阅读[贡献指南](CONTRIBUTING.md)参与改进；安全问题请参阅[安全政策](SECURITY.md)。
