import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import hud_switch as h
from t3_status import hud_evidence

with tempfile.TemporaryDirectory() as d:
    home = Path(d)
    env = dict(os.environ, HOME=d, USERPROFILE=d)
    h.HOME = home
    h.STATE = home / ".config/skill-hud/selected.json"
    for name in ("a", "b", "c"):
        path = home / ".agents/skills" / name / "SKILL.md"
        path.parent.mkdir(parents=True)
        path.write_text(
            f"---\nname: {name}\n---\n"
            + ("example text" if name != "c" else "x" * 25000),
            encoding="utf8",
        )

    def submit():
        result = subprocess.run(
            [sys.executable, h.__file__, "hook"],
            env=env,
            capture_output=True,
            input=b'{"hook_event_name":"UserPromptSubmit"}',
            check=True,
        )
        return (
            json.loads(result.stdout)
            .get("hookSpecificOutput", {})
            .get("additionalContext", "")
        )

    assert not submit()
    h.toggle("a", True)
    assert hud_evidence(submit()) == {"a": "已注入"}
    h.toggle("b", True)
    h.toggle("c", True)
    assert hud_evidence(submit()) == {"a": "已注入", "b": "已注入", "c": "待确认"}
    h.toggle("b", False)
    path.unlink()
    assert hud_evidence(submit()) == {"a": "已注入", "c": "文件缺失"}
    h.save([])
    assert not submit()
    print(
        "PASS isolated switch on, multi-select, prompt hook, long skill, switch off, missing file, reset"
    )
