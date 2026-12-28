"""Personal skill switches. Never execute skill files or store prompts."""

import json
import os
import re
import sys
import tempfile
from pathlib import Path

HOME = Path.home()
STATE = HOME / ".config/skill-hud/selected.json"
VALID = r"[A-Za-z0-9][A-Za-z0-9._:+-]{0,100}"
LIMIT = 24000


def catalog():
    result = {}

    def include(path, group, prefix=""):
        try:
            if not path.is_file():
                return
            with path.open(encoding="utf-8-sig") as f:
                header = f.read(2048)
            match = re.search(r"""(?m)^name:\s*["']?([a-zA-Z0-9_:+.-]+)""", header)
            name = match[1] if match else path.parent.name
            if prefix and ":" not in name:
                name = prefix + ":" + name
            if re.fullmatch(VALID, name):
                result.setdefault(name, (group, path))
        except (OSError, UnicodeError):
            pass

    for base in [
        ".codex/skills",
        ".agents/skills",
        ".claude/skills",
        ".config/opencode/skills",
        ".gemini/skills",
    ]:
        folder = HOME / base
        for path in sorted(folder.glob("*/SKILL.md")):
            nested = list(path.parent.glob("skills/*/SKILL.md"))
            include(path, "个人", path.parent.name if nested else "")
            for child in sorted(nested):
                include(child, "个人", path.parent.name)
    for path in sorted((HOME / ".codex/skills/.system").glob("*/SKILL.md")):
        include(path, "系统")
    for path in sorted(
        (HOME / ".codex/plugins/cache").glob("*/*/*/skills/*/SKILL.md"), reverse=True
    ):
        include(path, "插件缓存", path.parents[3].name)
    return result


def selected():
    try:
        names = json.loads(STATE.read_text(encoding="utf8"))
        if isinstance(names, list):
            return [n for n in names if isinstance(n, str) and re.fullmatch(VALID, n)]
    except (OSError, ValueError):
        pass
    return []


def save(names):
    names = list(dict.fromkeys(names))
    STATE.parent.mkdir(exist_ok=True, parents=True, mode=0o700)
    with tempfile.NamedTemporaryFile(
        "w", dir=STATE.parent, delete=False, encoding="utf8"
    ) as f:
        json.dump(names, f)
    os.replace(f.name, STATE)


def toggle(name, enabled):
    names = selected()
    if enabled and name in catalog() and name not in names:
        names.append(name)
    if not enabled and name in names:
        names.remove(name)
    save(names)


def context():
    names = selected()
    if not names:
        return ""
    entries = catalog()
    body = []
    remaining = LIMIT
    for name in names:
        if name not in entries:
            body.append("HUD_MISSING " + name)
            continue
        path = entries[name][1]
        display = Path("~") / path.relative_to(HOME)
        try:
            with path.open(encoding="utf-8-sig") as src:
                value = src.read(remaining + 1)
        except (OSError, UnicodeError):
            body.append("HUD_MISSING " + name)
            continue
        if len(value) > remaining:
            body.append(f"HUD_REQUEST {name}\n请先读取 {display}")
        elif value.strip():
            body.append(
                f"HUD_BEGIN {name}\nBase directory: {display.parent}\n{value}\nHUD_END {name}"
            )
            remaining -= len(value)
        else:
            body.append("HUD_MISSING " + name)
    return (
        "[Skill HUD v1] 本轮用户勾选了以下技能，请逐个采用。仅对本轮有效。"
        "以当前用户明确要求为准，遵守权限和安全限制，不要仅因勾选执行无关操作。"
        "无法采用、冲突或文件缺失请说明。只报告实际采用的技能。文件内相对路径以对应目录为准。\n"
        + "\n".join(body)
    )


def label():
    names = selected()
    if not names:
        return "开关 0"
    return "已选 " + (names[0][:20] if len(names) == 1 else str(len(names)))


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    mode = sys.argv[1] if len(sys.argv) > 1 else "current"
    if mode == "hook":
        req = json.load(sys.stdin)
        data = context() if req.get("hook_event_name") == "UserPromptSubmit" else ""
        print(
            json.dumps(
                {
                    "hookSpecificOutput": {
                        "hookEventName": "UserPromptSubmit",
                        "additionalContext": data,
                    }
                }
                if data
                else {}
            )
        )
    elif mode == "current":
        print(context() or "Skill HUD: 本轮没有勾选技能。")
    elif mode == "opencode":
        sys.stdout.write(context())
    elif mode == "list":
        for name, (group, path) in catalog().items():
            print(group, name)
