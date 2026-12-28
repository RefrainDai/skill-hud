"""Read local T3 Code projections and optional Codex token counters."""

import json
import os
import re
import shlex
import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from pathlib import Path

import hud_switch

HOME = Path.home()
DB = Path(os.getenv("T3_STATUS_DB", HOME / ".t3/userdata/statev2.sqlite"))
LOGS = Path(os.getenv("T3_STATUS_LOGS", HOME / ".codex/sessions"))
PREFIX = "orchestration_v2_projection_"
NAMES = {
    "codex": "Codex",
    "claudeAgent": "Claude",
    "claude": "Claude",
    "opencode": "OpenCode",
    "antigravity": "Antigravity",
    "copilot": "Copilot",
}
STATES = {
    "completed": "已完成",
    "failed": "失败",
    "interrupted": "已中断",
    "cancelled": "已取消",
    "canceled": "已取消",
    "queued": "排队",
    "running": "运行中",
    "waiting": "待处理",
    "pending": "等待中",
    "waiting_for_input": "待处理",
    "waiting_for_approval": "待处理",
}
FINISHED = {"completed", "failed", "interrupted", "cancelled", "canceled"}
NAME = hud_switch.VALID


def compact(n):
    if n is None:
        return "—"
    if n >= 1_000_000:
        return f"{n / 1_000_000:.2f}M"
    return f"{n / 1000:.1f}k" if n >= 1000 else str(n)


def shorten(value, n):
    value = " ".join(value.split())
    return value if len(value) <= n else value[: n - 1] + "…"


def reads(command):
    try:
        if re.match(r"^(?:\S*/)?(?:bash|sh|zsh|fish)\s", command):
            command = shlex.split(command)[-1]
        elif re.match(r"(?i)^.*?\b(?:powershell|pwsh)(?:\.exe)?\s", command):
            command = re.split(r"(?i)\s-command\s+", command, 1)[-1].strip('"')
        if "<<" in command:
            command = command.split("<<", 1)[0]
        lex = shlex.shlex(
            command.replace("\\", "/").replace("\n", ";"),
            posix=True,
            punctuation_chars=";&|",
        )
        lex.whitespace_split = True
        args = list(lex)
    except (IndexError, ValueError):
        return []
    result = []
    start, reader = True, False
    for word in args:
        if word in {"&&", "||", ";", "|", "&"}:
            start, reader = True, False
        elif start:
            reader = Path(word).name.lower() in {
                "cat",
                "head",
                "less",
                "sed",
                "tail",
                "more",
                "bat",
                "get-content",
                "gc",
            }
            start = False
        elif reader:
            match = re.search(r"(?:^|/)(" + NAME + r")/SKILL\.md$", word, re.IGNORECASE)
            if match:
                result.append(match[1])
    return result


def report(text):
    line = text.strip().split("\n", 1)[0][:350].replace(chr(96), "").replace("*", "")
    match = re.match(r"^[> #]*本轮\s*Skills?\s*[·:：|｜-]\s*(.*)", line, re.IGNORECASE)
    if match:
        for part in re.split("[|｜]", match[1]):
            for name in re.findall(NAME, part):
                yield name, "沿用·自报" if "沿用" in part else "自报"


def hud_evidence(text):
    if "[Skill HUD v1]" not in text:
        return {}
    results = {}
    for kind, name in re.findall(
        r"(?m)^HUD_(END|REQUEST|MISSING) (" + NAME + r")\s*$", text
    ):
        results[name] = {"END": "已注入", "REQUEST": "待确认", "MISSING": "文件缺失"}[
            kind
        ]
    return results


@lru_cache(maxsize=1)
def aliases():
    return {
        path.parent.name: name
        for name, (group, path) in hud_switch.catalog().items()
        if group == "个人"
    }


def skills(db, thread, run):
    found = {}
    rows = db.execute(
        f"""
        SELECT type,status,CASE WHEN type='command_execution' AND instr(payload_json,'hud_switch.py')>0 THEN substr(json_extract(payload_json,'$.output'),1,60000) END,CASE type WHEN 'command_execution' THEN json_extract(payload_json,'$.input')
          WHEN 'dynamic_tool' THEN coalesce(json_extract(payload_json,'$.input.skill'),json_extract(payload_json,'$.input.name'))
          ELSE substr(json_extract(payload_json,'$.text'),1,2048) END
        FROM {PREFIX}turn_items WHERE thread_id=? AND run_id=? AND
        ((type='command_execution' AND status='completed' AND json_extract(payload_json,'$.exitCode')=0
          AND (instr(payload_json,'SKILL.md')>0 OR instr(payload_json,'hud_switch.py')>0))
        OR (type='assistant_message' AND json_extract(payload_json,'$.phase')='final_answer')
        OR (type='dynamic_tool' AND lower(json_extract(payload_json,'$.toolName'))='skill')
        OR type='user_message') ORDER BY ordinal""",
        (thread, run),
    )
    for kind, status, output, value in rows:
        if not isinstance(value, str):
            continue
        if kind == "command_execution" and len(value) < 8192:
            if (
                "hud_switch.py" in value
                and "current" in value
                and isinstance(output, str)
            ):
                for name, source in hud_evidence(output).items():
                    found[name] = "已读取" if source == "已注入" else source
            for name in reads(value):
                name = aliases().get(name, name)
                if found.get(name) not in ("已调用", "调用失败"):
                    found[name] = "已读取"
        elif kind == "user_message":
            for name in re.findall(
                r"(?:^|\s)\$(" + NAME + r")(?=\s|$|[，。！？、,])", value
            ):
                found.setdefault(name, "待确认")
        elif kind == "dynamic_tool" and re.fullmatch(NAME, value):
            found[value] = {"completed": "已调用", "failed": "调用失败"}.get(
                status, "待确认"
            )
        elif kind == "assistant_message":
            for name, source in report(value):
                if found.get(name) in (None, "待确认"):
                    found[name] = source
    return found


INJECTION = re.compile(
    r"^<skill>\s*<name>("
    + NAME
    + r")</name>\s*<path>[^<>\n]+[\\/]SKILL\.md</path>\s*\S.+</skill>$",
    re.DOTALL,
)


class Counters:
    """Track deltas per native turn. Rollouts may resume with a large carried total."""

    def __init__(self):
        self.offset = 0
        self.turn = self.previous = self.base = None
        self.counts = {}
        self.loaded = {}

    def update(self, path):
        with path.open("rb") as src:
            if os.fstat(src.fileno()).st_size < self.offset:
                self.__init__()
            src.seek(self.offset)
            for line in src:
                if not line.endswith(b"\n"):
                    break
                self.offset += len(line)
                if (
                    b"[Skill HUD v1]" not in line
                    and b"<skill>" not in line
                    and b'"token_count"' not in line
                    and b'"task_started"' not in line
                ):
                    continue
                try:
                    item = json.loads(line)
                except ValueError:
                    continue
                if item.get("type") == "response_item" and self.turn:
                    msg = item["payload"]
                    if msg.get("type") == "message" and msg.get("role") in (
                        "user",
                        "developer",
                        "system",
                    ):
                        for block in msg.get("content", []):
                            data = hud_evidence(block.get("text", ""))
                            if data:
                                self.loaded.setdefault(self.turn, {}).update(data)
                    if msg.get("type") == "message" and msg.get("role") == "user":
                        for block in msg.get("content", []):
                            if block.get("type") == "input_text":
                                match = INJECTION.fullmatch(
                                    block.get("text", "").strip()
                                )
                                if match:
                                    self.loaded.setdefault(self.turn, {})[match[1]] = (
                                        "已加载"
                                    )
                    continue
                if item.get("type") != "event_msg":
                    continue
                event = item["payload"]
                if event.get("type") == "task_started":
                    self.turn = event.get("turn_id")
                    self.base = self.previous
                elif event.get("type") == "token_count" and event.get("info"):
                    info = event["info"]
                    total = (info.get("total_token_usage") or {}).get("total_tokens")
                    last = (info.get("last_token_usage") or {}).get("total_tokens")
                    if not isinstance(total, int):
                        continue
                    if self.base is None or total < self.base:
                        if not isinstance(last, int):
                            continue
                        self.base = max(0, total - last)
                    if self.turn:
                        self.counts[self.turn] = total - self.base
                    self.previous = total


@lru_cache(maxsize=48)
def counter(path):
    return Counters()


class Usage:
    def __init__(self):
        self.paths = {}
        self.seen = set()

    def get(self, session, turn, evidence):
        if not session or not turn or not re.fullmatch(r"[a-f0-9-]{36}", session):
            return None
        if (session, turn) not in self.seen:
            self.seen.add((session, turn))
            self.paths[session] = sorted(
                LOGS.glob(f"*/*/*/rollout-*-{session}*.jsonl"), reverse=True
            )
        for path in self.paths[session]:
            stats = counter(path)
            try:
                stats.update(path)
            except OSError:
                continue
            evidence.update(stats.loaded.get(turn, {}))
            if turn in stats.counts:
                return stats.counts[turn]
        self.seen.discard((session, turn))
        return None


@dataclass
class Run:
    key: str
    project: str
    agent: str
    model: str
    status: str
    stamp: str
    evidence: dict
    tokens: int | None
    context: int | None

    @property
    def live(self):
        return self.status not in FINISHED

    @property
    def state(self):
        return STATES.get(self.status, self.status)

    @property
    def clock(self):
        return (
            datetime.fromisoformat(self.stamp.replace("Z", "+00:00"))
            .astimezone()
            .strftime("%m/%d %H:%M")
        )

    def summary(self):
        parts = []
        if self.tokens is not None:
            parts.append(f"本轮 {compact(self.tokens)} tokens")
        if self.context is not None:
            parts.append(f"上下文 {self.context}%")
        return "   ·   ".join(parts) or "用量未上报"

    def details(self):
        return (
            "   ".join(f"{name} ({origin})" for name, origin in self.evidence.items())
            or "未检测到 Skill"
        )


class Monitor:
    def __init__(self, path=DB):
        self.path = path
        self.usage = Usage()
        self.previous = None
        self.cache = {}
        self.pending = {}
        self.requested = {}
        self.settle = {}

    def poll(self):
        now = time.monotonic()
        with closing(
            sqlite3.connect(
                self.path.resolve().as_uri() + "?mode=ro", uri=True, timeout=0.35
            )
        ) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA query_only=ON")
            db.execute("BEGIN")
            rows = db.execute(f"""
                SELECT r.run_id, r.thread_id, r.status, r.requested_at, r.completed_at,
                    r.provider, p.title, json_extract(r.payload_json,'$.modelSelection.model') model,
                    r.run_id IN (SELECT n.run_id FROM {PREFIX}runtime_requests q JOIN {PREFIX}nodes n
                        ON n.node_id=q.node_id WHERE q.resolved_at IS NULL
                        AND q.status IN ('pending','open','requested','waiting')) waiting
                FROM {PREFIX}runs r JOIN {PREFIX}threads t ON r.thread_id=t.thread_id
                LEFT JOIN projection_projects p ON t.project_id=p.project_id
                WHERE t.deleted_at IS NULL AND t.archived_at IS NULL AND r.status!='rolled_back'
                ORDER BY (r.completed_at IS NULL) DESC, coalesce(r.completed_at,r.requested_at) DESC
                LIMIT 40""").fetchall()
            result = []
            for r in rows:
                key = r["run_id"]
                cached = self.cache.get(key)
                if (
                    cached
                    and cached.stamp == r["completed_at"]
                    and cached.status == r["status"]
                ):
                    result.append(cached)
                    continue
                turns = db.execute(
                    f"""
                    SELECT p.driver, json_extract(p.payload_json,'$.nativeThreadRef.nativeId') session,
                        json_extract(t.payload_json,'$.nativeTurnRef.nativeId') turn,
                        json_extract(t.payload_json,'$.tokenUsage.usedTokens') used,
                        json_extract(t.payload_json,'$.tokenUsage.maxTokens') capacity
                    FROM {PREFIX}run_attempts a JOIN {PREFIX}provider_turns t ON a.attempt_id=t.run_attempt_id
                    JOIN {PREFIX}provider_threads p ON t.provider_thread_id=p.provider_thread_id
                    WHERE a.run_id=? ORDER BY t.started_at DESC""",
                    (key,),
                ).fetchall()
                driver = turns[0]["driver"] if turns else r["provider"]
                context = None
                if turns and turns[0]["capacity"] and turns[0]["used"] is not None:
                    context = round(100 * turns[0]["used"] / turns[0]["capacity"])
                evidence = skills(db, r["thread_id"], key)
                counts = {
                    t["turn"]: self.usage.get(t["session"], t["turn"], evidence)
                    for t in turns
                    if t["driver"] == "codex"
                }
                tokens = (
                    sum(counts.values())
                    if counts and None not in counts.values()
                    else None
                )
                if (
                    key not in self.requested
                    and self.previous is not None
                    and key not in self.previous
                    and (not r["completed_at"] or r["requested_at"] > self.last_seen)
                ):
                    self.requested[key] = hud_switch.selected()
                for name in self.requested.get(key, []):
                    evidence.setdefault(name, "待确认")
                for name, source in evidence.items():
                    if source == "待确认" and (
                        r["completed_at"]
                        or now - self.pending.setdefault((key, name), now) >= 8
                    ):
                        evidence[name] = "未确认"
                item = Run(
                    key,
                    r["title"] or "T3",
                    NAMES.get(driver, driver or "Agent"),
                    r["model"] or "",
                    "waiting"
                    if r["waiting"] and not r["completed_at"]
                    else r["status"],
                    r["completed_at"] or r["requested_at"],
                    evidence,
                    tokens,
                    context,
                )
                result.append(item)
        changes = []
        if self.previous is not None:
            for item in result:
                old = self.previous.get(item.key)
                if old is None:
                    if item.live or item.stamp > self.last_seen:
                        changes.append(item)
                elif old.evidence != item.evidence or (
                    old.status != item.status
                    and (not item.live or item.status == "waiting")
                ):
                    changes.append(item)
        self.previous = {x.key: x for x in result}
        self.last_seen = max(
            [getattr(self, "last_seen", "")] + [x.stamp for x in result]
        )
        self.requested = {k: v for k, v in self.requested.items() if k in self.previous}
        self.pending = {
            k: v
            for k, v in self.pending.items()
            if k[0] in self.previous and self.previous[k[0]].live
        }
        self.settle = {
            x.key: self.settle.get(x.key, now if x in changes else now - 11)
            for x in result
            if not x.live
        }
        self.cache = {
            x.key: x for x in result if not x.live and now - self.settle[x.key] >= 10
        }
        return result, changes


def tone(rows):
    live = [x for x in rows if x.live]
    sources = {s for x in live for s in x.evidence.values()}
    if sources & {"文件缺失", "调用失败"} or (
        not live and rows and rows[0].status == "failed"
    ):
        return "error"
    if any(x.status == "waiting" for x in live) or sources & {"待确认", "未确认"}:
        return "attention"
    return "active" if live else "idle"


def headline(rows):
    active = [x for x in rows if x.live]
    if not active:
        return "Skill HUD  ·  空闲"
    row = active[0]
    prefix = row.agent + (f" +{len(active) - 1}" if len(active) > 1 else "")
    if row.status != "running":
        prefix += " " + row.state
    if not row.evidence:
        return prefix + "  ·  未检测到 Skill"
    pairs = list(row.evidence.items())
    name, source = next(
        (p for p in pairs if p[1] in ("文件缺失", "调用失败", "未确认", "待确认")),
        pairs[-1],
    )
    extra = f" +{len(pairs) - 1}" if len(pairs) > 1 else ""
    return f"{prefix}  ·  {shorten(name, 23)} {source}{extra}"


def notice(x):
    return (
        f"{x.agent}  ·  {x.state}",
        "\n".join(f"{s}   {n}" for n, s in x.evidence.items()) or "未检测到 Skill",
    )


if __name__ == "__main__":
    data, _ = Monitor().poll()
    print(headline(data))
    for x in data[:4]:
        print(x.clock, x.project, x.agent, x.state, x.details(), x.summary())
