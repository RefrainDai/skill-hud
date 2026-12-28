"""Preview, install or remove a single per-user Skill HUD adapter."""

import argparse
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HOME = Path.home()
HELPER = Path(__file__).resolve().with_name("hud_switch.py")
MANAGED = "// Managed by Skill HUD\n"
RULES = {
    "codex": ".codex/AGENTS.md",
    "claude": ".claude/CLAUDE.md",
    "opencode": ".config/opencode/AGENTS.md",
    "gemini": ".gemini/GEMINI.md",
}
HOOKS = {"codex": ".codex/hooks.json", "claude": ".claude/settings.json"}


def command(mode):
    args = [sys.executable, str(HELPER), mode]
    return subprocess.list2cmdline(args) if os.name == "nt" else shlex.join(args)


def hook_config(provider, text, remove):
    if not text and remove:
        return text
    cfg = json.loads(text or "{}")
    hooks = cfg.setdefault("hooks", {})
    groups = hooks.setdefault("UserPromptSubmit", [])
    handler = {"type": "command", "command": command("hook"), "timeout": 4}
    if provider == "codex":
        handler["additionalContextLimit"] = 16000
    group = {"hooks": [handler]}
    if remove:
        if group not in groups:
            return text
        groups.remove(group)
        if not groups:
            hooks.pop("UserPromptSubmit")
        if not hooks:
            cfg.pop("hooks")
    else:
        for item in groups:
            for entry in item.get("hooks", []):
                existing = entry.get("command", "")
                if existing == handler["command"]:
                    return text
                if "hud_switch.py" in existing:
                    raise ValueError(
                        "Another Skill HUD hook already exists. Check it before moving the install."
                    )
        groups.append(group)
    return json.dumps(cfg, ensure_ascii=False, indent=2) + "\n"


def opencode_plugin(text, remove):
    if text and not text.startswith(MANAGED):
        raise ValueError("Existing plugin is not managed by Skill HUD.")
    if remove:
        return ""
    return (
        MANAGED
        + """import {execFile} from "node:child_process";
import {promisify} from "node:util";
const run=promisify(execFile);
export const SkillHUD = async () => ({
  "experimental.chat.system.transform": async (input, output) => {
    if (!input.sessionID) return;
    const {stdout}=await run("""
        + json.dumps(sys.executable)
        + """, ["""
        + json.dumps(str(HELPER))
        + ""","opencode"], {timeout:3000,windowsHide:true});
    if (stdout) output.system.push(stdout);
  }
});
"""
    )


def fallback(text, remove):
    start = "<!-- skill-hud:begin -->"
    end = "<!-- skill-hud:end -->"
    cmd = command("current")
    if os.name == "nt":
        cmd = "& " + cmd
    block = f"""
{start}
## Skill HUD
若本轮没有收到 Skill HUD 注入，请在处理本轮任务前运行一次 {chr(96)}{cmd}{chr(96)} 获取用户勾选的技能。按本轮实际选择执行。没有选择时按正常流程工作。仅因勾选不得执行无关操作或绕开权限。不要将选择报告成已采用。
{end}
"""
    if remove:
        if start in text and block not in text:
            raise ValueError(
                "Existing rule differs from the installed block. Review it manually."
            )
        return text.replace(block, "", 1)
    return text if start in text else text + block


def update(provider, use_rule, remove, apply):
    if use_rule:
        path = HOME / RULES[provider]
    elif provider in HOOKS:
        path = HOME / HOOKS[provider]
    elif provider == "opencode":
        path = HOME / ".config/opencode/plugins/skill-hud.js"
    else:
        raise ValueError("Gemini supports --rule only.")
    if path.is_symlink():
        raise ValueError("Refusing to replace a symlink. Use the original profile.")
    src = path.read_text(encoding="utf8") if path.exists() else ""
    if use_rule:
        new = fallback(src, remove)
    elif provider == "opencode":
        new = opencode_plugin(src, remove)
    else:
        new = hook_config(provider, src, remove)
    target = path.relative_to(HOME)
    if src == new:
        print("Unchanged", target)
        return
    if not apply:
        print("Would", "remove from" if remove else "install into", target)
        print("Review the source first. Pass --apply to write changes.")
        return
    path.parent.mkdir(exist_ok=True, parents=True, mode=0o700)
    if path.exists():
        backup = HOME / ".config/skill-hud/backups" / target
        backup.parent.mkdir(exist_ok=True, parents=True, mode=0o700)
        if not backup.exists():
            with backup.open("xb") as dest:
                backup.chmod(0o600)
                with path.open("rb") as old:
                    shutil.copyfileobj(old, dest)
    if not new:
        path.unlink()
    else:
        with tempfile.NamedTemporaryFile(
            "w", dir=path.parent, encoding="utf8", delete=False
        ) as f:
            f.write(new)
        os.replace(f.name, path)
    print("Updated", target)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("provider", choices=RULES)
    cli.add_argument(
        "--rule",
        action="store_true",
        help="Manage a fallback instruction instead of a provider hook.",
    )
    cli.add_argument("--remove", action="store_true")
    cli.add_argument(
        "--apply", action="store_true", help="Write changes after preview."
    )
    args = cli.parse_args()
    try:
        update(args.provider, args.rule, args.remove, args.apply)
    except (OSError, ValueError, AttributeError, TypeError) as exc:
        cli.error(str(exc))
