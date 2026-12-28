# Skill HUD

**在桌面上勾选技能，发完消息就能看到本轮的加载状态。**

Skill HUD 是给 [T3 Code](https://github.com/pingdotgg/t3code) 用的独立桌面工具。你可以在 Linux 顶栏或 Windows 悬浮条上选择本地技能。接入智能体后，接下来的每一轮都会请求使用这些技能，不必反复输入 `$skill`。

![同一轮对话的状态示意。已选数量保持为 1，study-guide 从待确认变为已注入。](preview.svg)

例如，你在菜单里勾选了 `study-guide`，然后发了一句“帮我解释这道题”。右侧的 **已选 1** 表示你的偏好。左侧先显示 **待确认**。当 HUD 在本轮 Codex 日志中读到对应的技能内容标记时，才会显示 **已注入**。这说明上下文里出现了技能内容，无法证明模型执行了每条指令。

**为什么叫 HUD？** HUD 是 *Heads-Up Display*（抬头显示）的缩写。你可以继续看代码或聊天，抬眼就知道这轮请求的技能有没有加载。

[快速开始](#快速开始) · [接入智能体](#接入智能体) · [读懂状态](#读懂状态) · [常见问题](#常见问题) · [隐私说明](PRIVACY.md)

## 快速开始

先启动桌面程序观察现有会话。想让勾选的技能随每轮请求一起发送，再完成[智能体接入](#接入智能体)。

需要 Python 3.10+、支持 JSON 的 SQLite，以及当前电脑上可读取的 T3 Code 会话数据。只有远程服务器保存了会话数据时，本机 HUD 无法直接看到这些会话。

```sh
git clone https://github.com/RefrainDai/skill-hud.git
cd skill-hud
```

也可以[下载源码 ZIP](https://github.com/RefrainDai/skill-hud/archive/refs/heads/main.zip)，解压后进入项目目录。请选一个长期保留的位置，适配器会记录脚本路径。

### Ubuntu / GNOME

确保桌面已启用 AppIndicator 扩展。在终端运行以下命令后，点击顶栏的脉冲图标打开菜单。部分桌面只显示图标，展开菜单可看详细状态。

```sh
sudo apt install python3-gi gir1.2-gtk-3.0 gir1.2-ayatanaappindicator3-0.1 gir1.2-notify-0.7
/usr/bin/python3 indicator.py
```

### Windows

安装带 Tk 的 Python 3.10+。在 PowerShell 中运行以下命令。

```powershell
py -3 windows_bar.pyw
```

右键打开技能菜单，左键查看最近各轮，拖动浮条调整位置。此客户端尚未完成 Windows 实机验证。

## 接入智能体

> [!IMPORTANT]
> 初始选择为空。**开关按操作系统用户保存**，所有启用了适配器的项目和会话共享同一份选择，也可能影响 T3 之外的客户端。勾选的技能内容会交给智能体，可能随请求发往模型服务。请先检查技能内容并阅读[隐私说明](PRIVACY.md)。

### 以 Codex 为例

在源码目录另开一个终端。先预览目标文件，确认后再执行带 `--apply` 的命令。以下命令在 Windows 上可将 `python3` 换成 `py -3`。

```sh
python3 adapters.py codex
python3 adapters.py codex --apply
```

1. 在 T3 使用的 Codex 配置中打开 `/hooks`，审核 `UserPromptSubmit` 下指向 [hud_switch.py](hud_switch.py) 的命令。确认信任后重启智能体会话。使用多个配置时可能需要分别审核。
2. 在 HUD 菜单的「个人技能」里勾选一个熟悉的技能，发送普通消息。可以观察顶栏或浮条上的状态变化，展开「最近各轮」查看各项记录。
3. 取消勾选，再发送一条消息。HUD 会停止主动请求这个技能。智能体仍可能根据任务自行选用它，旧对话里也可能留有先前的指令。

### 其他接入方式

只需配置自己使用的智能体。下表命令均为预览，确认目标后在末尾加 `--apply` 写入配置。

| 智能体 | 预览命令 | 工作方式 |
| --- | --- | --- |
| Codex | `python3 adapters.py codex` | 在用户级 `hooks.json` 添加提交消息时运行的钩子 |
| Claude Code | `python3 adapters.py claude` | 在用户级 `settings.json` 添加同类钩子 |
| OpenCode | `python3 adapters.py opencode` | 实验性插件，在构建系统提示时读取选择 |
| Gemini | `python3 adapters.py gemini --rule` | 通过 `GEMINI.md` 请求智能体主动读取选择 |

前三种也可以单独使用 `--rule` 安装备用规则。规则依赖模型主动执行本地命令，可能增加一次工具调用。安装器不会替你批准钩子。各客户端提供的日志不同，**支持发送技能请求与能否识别加载记录是两件事**。

## 读懂状态

| 界面显示 | 本轮发生了什么 |
| --- | --- |
| 已选 | 你在菜单中保存了偏好，下一轮开始请求 |
| 待确认 | 观察到技能点名或勾选项，正在等待进一步记录 |
| 未确认 | 等待约 8 秒或本轮已结束，仍缺少记录。后续证据可以更新状态 |
| 已注入 | 对应轮次的日志出现了 HUD 的技能正文结束标记 |
| 已加载 | Codex 日志中出现原生技能内容块 |
| 已读取 | 检测到成功执行的读取命令，可能只读取了部分内容 |
| 已调用 / 调用失败 | T3 记录了 Skill 工具的执行结果 |
| 自报 / 沿用·自报 | 智能体在回复第一行声明使用或沿用了技能 |
| 文件缺失 | 找不到技能、内容为空或无法读取文件 |

桌面程序约每 800 毫秒检查一次，最多展示最近 40 轮。新一轮开始、技能证据变化、任务完成或需要处理时都可以收到通知。多会话并行时，展开详情查看每一轮。Codex 本轮累计用量包含缓存输入，和当前上下文占用率分开显示。

## 常见问题

<details>
<summary>为什么勾选后一直显示「未确认」？</summary>

先检查当前智能体是否接入，Codex 钩子是否已获得信任，以及 T3 使用的配置是否与安装目标一致。只有状态栏在运行时，勾选操作仍会保存，但自动请求需要适配器。日志可能延迟、被压缩或缺少特定事件。单凭「未确认」无法判定加载失败。

</details>

<details>
<summary>菜单里找不到技能，或者出现重复名称怎么办？</summary>

运行 `python3 hud_switch.py list` 查看本机可识别的名称。程序扫描用户目录下的 `.codex/skills`、`.agents/skills`、`.claude/skills`、`.config/opencode/skills` 和 `.gemini/skills`，也会检查 Codex 系统技能与插件缓存。重名时保留先发现的条目。插件缓存中的说明文件不能保证对应工具已启用。

程序不附带示例技能。Linux 菜单约每 15 秒刷新目录，Windows 可重新打开右键菜单。

</details>

<details>
<summary>为什么显示「T3 暂不可用」或缺少用量？</summary>

| 数据源 | 默认位置 | 可覆盖的环境变量 |
| --- | --- | --- |
| T3 Code 会话数据库 | `~/.t3/userdata/statev2.sqlite` | `T3_STATUS_DB` |
| Codex 会话日志目录 | `~/.codex/sessions` | `T3_STATUS_LOGS` |

如果数据在其他位置，请在启动桌面程序前设置对应变量。HUD 只读访问 T3 内部的 v2 数据表，版本变化可能需要更新查询。缺少 Codex 日志时，部分加载记录和本轮用量可能无法显示。

</details>

## 停用与卸载

- **只想停止自动请求**，在菜单中选「全部关闭」。单独退出桌面程序会保留选择，已安装的钩子仍可能执行。
- **移除适配器**，使用原目录与安装时的 Python 解释器，先预览再应用。换成实际的智能体名称，安装时用了 `--rule` 就保留该参数。

```sh
python3 adapters.py codex --remove
python3 adapters.py codex --remove --apply
```

重启智能体会话并确认配置后再删除源码。选择、静音设置和首次修改前的配置备份位于 `~/.config/skill-hud/`。备份可能含有私密信息，请勿上传。

## 本地测试

以下测试使用临时目录和模拟数据，无需登录模型服务。分别验证开关与注入、多会话状态识别、配置安装与移除。

```sh
python3 test_switches.py
python3 test_hud.py
python3 test_adapters.py
```

如需[反馈问题](https://github.com/RefrainDai/skill-hud/issues)，请附上平台、软件版本、复现步骤和脱敏后的状态描述，避免粘贴完整日志、对话或配置文件。
