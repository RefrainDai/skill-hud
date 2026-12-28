# Skill HUD

T3 Code 的桌面技能开关。勾选想在接下来几轮使用的技能，发送普通消息，查看本轮出现了哪些加载证据。支持 Linux 顶栏和 Windows 悬浮条，界面以中文显示。

```text
Codex  ·  study-guide 已注入   │   已选 2

每轮自动请求 · 已选 2 · 下轮生效
  ☑ study-guide
  ☑ concise-writing
  个人技能              ›
  系统技能              ›
  插件缓存技能          ›
  全部关闭
```

以上为示例。初次运行时没有勾选项。桌面程序从本机已安装的技能目录生成菜单，不附带任何技能。选择按操作系统用户保存，影响该用户启用适配器的所有会话，包括在 T3 之外使用同一配置的客户端。

## 先试用状态栏

需要 Python 3.10 或更高版本、支持 JSON 的 SQLite 及本地 T3 Code 数据。将源码放在固定目录，进入该目录后运行命令。桌面显示独立于自动请求功能，可以先观察再安装适配器。

### Linux

在 Ubuntu GNOME 上安装 GTK 3、Ayatana AppIndicator、libnotify 和 Python GI 绑定。桌面需开启 AppIndicator 扩展。

```sh
sudo apt install python3-gi gir1.2-gtk-3.0 gir1.2-ayatanaappindicator3-0.1 gir1.2-notify-0.7
/usr/bin/python3 indicator.py
```

点击顶栏图标打开菜单。个人、系统和缓存技能分组显示。桌面不支持标签时，点击图标查看文字。

### Windows

安装包含 Tk 的 Python。在 PowerShell 中从源码目录运行以下命令。

```powershell
py -3 windows_bar.pyw
```

右键开关，左键看历史，拖动浮条调整位置。确认可用后可用 pythonw.exe 启动。Windows 客户端仍需在目标环境验证。

## 开启每轮自动请求

先阅读 [隐私说明](PRIVACY.md)。最小安装只需选择一个适配器。以下以 Codex 为例，首条只预览，第二条修改当前用户配置。Windows 可将 python3 换成 py -3。

```sh
python3 adapters.py codex
python3 adapters.py codex --apply
```

在使用的 Codex 配置中运行 `/hooks`，检查 UserPromptSubmit 下指向本目录 hud_switch.py 的命令。确认信任后，重新启动智能体会话。T3 的独立配置可能需要分别审核。程序不会自动批准钩子。

| 参数 | 接入方式 |
| --- | --- |
| `codex` | 在用户 hooks.json 中增加 UserPromptSubmit 命令 |
| `claude` | 在用户 settings.json 中增加 UserPromptSubmit 命令 |
| `opencode` | 安装实验性的系统提示插件，在构建上下文时读取当前选择 |
| `gemini --rule` | 向用户级 GEMINI.md 追加一段读取当前选择的规则 |

对于其他三种适配器也可单独使用 `--rule` 管理备用规则。备用规则依赖模型执行本地命令，可能增加一轮工具调用。它不改变钩子信任状态。默认使用标准用户目录，安装器会拒绝覆盖符号链接。已有自定义配置时请先检查目标位置。

1. 选择一个内容可信、容易识别效果的技能。
2. 在 T3 发送一条普通消息。新一轮开始、证据变化和结束时可收到桌面通知。
3. 关闭开关，再发一条消息。HUD 将停止主动请求该技能。客户端仍可能自行选择它，历史上下文也可能保留先前的指令。

## 读懂反馈

| 状态 | 依据 |
| --- | --- |
| 已选 | 当前用户设置，供后续请求使用 |
| 待确认 / 未确认 | 看到点名或开关选择，约 8 秒或本轮结束仍无进一步信号时改为未确认 |
| 已加载 / 已注入 | 在对应 Codex 轮次的日志发现技能块或 HUD 内容标记 |
| 已读取 | 成功执行的命令与技能读取模式匹配，可能只是部分读取 |
| 已调用 / 调用失败 | T3 记录的 Skill 工具执行结果 |
| 自报 / 沿用·自报 | 智能体在回复第一行声明本轮使用的技能 |
| 文件缺失 | 找不到所选技能，或内容为空、无权读取 |

显示的是可观察线索，不能证明模型遵循了全部要求。T3 版本、会话压缩和日志格式会影响识别，部分来源可能漏报或误报。缓存目录中有说明文件也不代表相应插件可用。

## 排查

- 在终端运行 `python3 hud_switch.py list` 查看本地技能目录。只在自己的设备上查看输出。
- 如显示 T3 暂不可用，检查环境变量 `T3_STATUS_DB` 和 `T3_STATUS_LOGS`。默认读取 `~/.t3/userdata/statev2.sqlite` 和 `~/.codex/sessions`。读取依赖 T3 内部的 v2 数据表，版本变化可能需要适配。
- 每 800 毫秒检查最近 40 轮。Codex 累计用量含缓存输入，上下文占用率单独显示。其他智能体取决于 T3 提供的事件。
- 使用隔离的模拟数据运行测试，无需登录模型或连接生产数据库。

```sh
python3 test_switches.py
python3 test_hud.py
python3 test_adapters.py
```

## 卸载

先在菜单中全部关闭，再退出桌面程序。退出程序本身不会禁用已安装的钩子。用安装时的解释器和原目录执行以下命令，按实际情况替换提供方并保留原有的 `--rule` 参数。

```sh
python3 adapters.py codex --remove
python3 adapters.py codex --remove --apply
```

安装器仅移除匹配的条目。检查配置后再移除源码。如不再需要，可手动清理 `~/.config/skill-hud` 中的选择、静音设置和本地备份。
