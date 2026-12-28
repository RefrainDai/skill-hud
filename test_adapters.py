"""Test providers against a disposable home, with no network or real credentials."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

import adapters


def test():
    with TemporaryDirectory() as tmp:
        adapters.HOME = home = Path(tmp)
        for provider, value in adapters.HOOKS.items():
            file = home / value
            file.parent.mkdir()
            before = {
                "hooks": {
                    "UserPromptSubmit": [
                        {"hooks": [{"type": "command", "command": "echo example"}]}
                    ]
                },
                "extra": True,
            }
            file.write_text(json.dumps(before), encoding="utf8")
            adapters.update(provider, False, False, False)
            assert json.loads(file.read_text(encoding="utf8")) == before
            for _ in range(2):
                adapters.update(provider, False, False, True)
            after = json.loads(file.read_text(encoding="utf8"))
            assert len(after["hooks"]["UserPromptSubmit"]) == 2
            adapters.update(provider, False, True, True)
            assert json.loads(file.read_text(encoding="utf8")) == before
            backup = home / ".config/skill-hud/backups" / value
            assert json.loads(backup.read_text(encoding="utf8")) == before
        for provider, value in adapters.RULES.items():
            file = home / value
            file.parent.mkdir(exist_ok=True, parents=True)
            file.write_text("Keep this line\n", encoding="utf8")
            for _ in range(2):
                adapters.update(provider, True, False, True)
            assert file.read_text(encoding="utf8").count("skill-hud:begin") == 1
            adapters.update(provider, True, True, True)
            assert file.read_text(encoding="utf8") == "Keep this line\n"
        path = home / ".config/opencode/plugins/skill-hud.js"
        adapters.update("opencode", False, False, True)
        assert path.read_text(encoding="utf8").startswith(adapters.MANAGED)
        adapters.update("opencode", False, True, True)
        assert not path.exists()
        path.write_text("unrelated", encoding="utf8")
        try:
            adapters.update("opencode", False, False, True)
        except ValueError:
            pass
        else:
            raise AssertionError("Unmanaged file must not be overwritten")
        print("PASS preview, install, idempotence, backup, removal and conflict checks")


if __name__ == "__main__":
    test()
