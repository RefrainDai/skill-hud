"""Offline acceptance test, no production data or notifications."""

import json
import sqlite3
import tempfile
from pathlib import Path

import t3_status as hud


def test():
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        path = root / "test.sqlite"
        hud.LOGS = root
        hud.hud_switch.HOME = root
        hud.hud_switch.STATE = root / "selected.json"
        log = root / "2026/01/01" / ("rollout-test-" + "a" * 36 + ".jsonl")
        log.parent.mkdir(parents=True)
        db = sqlite3.connect(path)

        def sql(script):
            db.executescript(
                script.replace("@", hud.PREFIX).replace("SESSION_ID", "a" * 36)
            )

        sql("""
 CREATE TABLE projection_projects(project_id,title);
 CREATE TABLE @threads(thread_id,project_id,deleted_at,archived_at);
 CREATE TABLE @runs(run_id,thread_id,status,requested_at,completed_at,provider,payload_json);
 CREATE TABLE @runtime_requests(node_id,status,resolved_at);
 CREATE TABLE @nodes(node_id,run_id);
 CREATE TABLE @run_attempts(run_id,attempt_id);
 CREATE TABLE @provider_turns(run_attempt_id,provider_thread_id,payload_json,started_at);
 CREATE TABLE @provider_threads(driver,provider_thread_id,payload_json);
 CREATE TABLE @turn_items(thread_id,run_id,type,status,payload_json,ordinal);
 INSERT INTO @threads VALUES(1,1,NULL,NULL),(2,1,NULL,NULL);
 INSERT INTO @runs VALUES(0,1,'completed','2026-01-01','2026-01-02','codex','{}');
 """)
        m = hud.Monitor(path)
        assert not m.poll()[1]
        sql("""
 INSERT INTO @runs VALUES(1,1,'running','2026-01-03',NULL,'codex','{}');
 INSERT INTO @turn_items VALUES(1,1,'user_message','completed','{"text":"请用 $demo 和 $second"}',1);
 INSERT INTO @provider_threads VALUES('codex',1,'{"nativeThreadRef":{"nativeId":"SESSION_ID"}}');
 INSERT INTO @provider_turns VALUES(1,1,'{"nativeTurnRef":{"nativeId":"first"}}',1);
 INSERT INTO @run_attempts VALUES(1,1);
 """)
        assert m.poll()[1][0].evidence == {"demo": "待确认", "second": "待确认"}
        assert not m.poll()[1]
        m.pending[1, "demo"] -= 9
        assert m.poll()[1][0].evidence["demo"] == "未确认"

        def start(turn):
            return (
                json.dumps(
                    {
                        "type": "event_msg",
                        "payload": {"type": "task_started", "turn_id": turn},
                    }
                )
                + "\n"
            )

        tag = "<skill>\n<name>demo</name>\n<path>C:\\skills\\demo\\SKILL.md</path>\nabc\n</skill>"
        record = json.dumps(
            {
                "type": "response_item",
                "payload": {
                    "type": "message",
                    "role": "user",
                    "content": [{"type": "input_text", "text": tag}],
                },
            }
        )
        log.write_text(start("first") + record, encoding="utf8")
        assert not m.poll()[1]
        with log.open("a", encoding="utf8") as f:
            f.write("\n" + start("next"))
        assert m.poll()[1][0].evidence["demo"] == "已加载"
        assert not m.poll()[1]
        sql("""
 INSERT INTO @runs VALUES(2,2,'running','2026-01-04',NULL,'claude','{}');
 INSERT INTO @runs VALUES(3,1,'running','2026-01-05',NULL,'codex','{}');
 INSERT INTO @provider_turns VALUES(3,1,'{"nativeTurnRef":{"nativeId":"next"}}',2);
 INSERT INTO @run_attempts VALUES(3,3);
 """)
        changes = m.poll()[1]
        assert len(changes) == 2 and all(not x.evidence for x in changes)
        sql(
            """INSERT INTO @turn_items VALUES(2,2,'dynamic_tool','failed','{"toolName":"Skill","input":{"skill":"demo"}}',2);"""
        )
        rows, changes = m.poll()
        assert hud.tone(rows) == "error" and changes[0].evidence == {"demo": "调用失败"}
        sql("""UPDATE @turn_items SET status='completed' WHERE run_id=2;
 INSERT INTO @turn_items VALUES(1,1,'assistant_message','completed','{"phase":"final_answer","text":"本轮 Skill · 新用 demo ｜ 沿用 abc"}',3);
 UPDATE @runs SET status='completed',completed_at='2026-01-06' WHERE run_id=1;""")
        changed = {x.key: x.evidence for x in m.poll()[1]}
        assert changed == {
            1: {"second": "未确认", "demo": "已加载", "abc": "沿用·自报"},
            2: {"demo": "已调用"},
        }
        assert not m.poll()[1]
        assert hud.reads(r"Get-Content 'C:\foo\bar\SKILL.md'") == ["bar"]
        assert not hud.reads("echo cat /foo/demo/SKILL.md")
        db.close()
        print(
            "PASS starts, deduplication, timeout, late injection, partial lines, concurrent runs, turn isolation, failure, recovery, report, completion, PowerShell"
        )


if __name__ == "__main__":
    test()
