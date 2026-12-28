"""Ubuntu GNOME status notifier for T3 Code."""

import logging
import os
import shutil
import signal
import sqlite3
import subprocess
import time
from pathlib import Path

import hud_switch as switches

ROOT = Path(__file__).resolve().parent
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("AyatanaAppIndicator3", "0.1")
gi.require_version("Notify", "0.7")
from gi.repository import AyatanaAppIndicator3 as Panel
from gi.repository import GLib, Gtk, Notify

from t3_status import Monitor, headline, notice, shorten, tone

MUTE = Path.home() / ".config/skill-hud/muted"


def line(menu, label, callback=None):
    item = Gtk.MenuItem.new_with_label(label)
    if callback:
        item.connect("activate", lambda *_: callback())
    else:
        item.set_sensitive(False)
    menu.append(item)
    return item


def separator(menu):
    menu.append(Gtk.SeparatorMenuItem())


class StatusBar:
    def __init__(self):
        self.monitor = Monitor()
        self.last = None
        self.entries = switches.catalog()
        self.refresh_at = time.monotonic() + 15
        self.selection = None
        self.icon = "idle"
        self.tray = Panel.Indicator.new(
            "t3-agent-status",
            str(ROOT / "idle.svg"),
            Panel.IndicatorCategory.APPLICATION_STATUS,
        )
        self.tray.set_title("Skill HUD")
        self.menu = Gtk.Menu()
        self.tray.set_menu(self.menu)
        self.tray.set_status(Panel.IndicatorStatus.ACTIVE)
        Notify.init("Skill HUD")
        self.notifications = {}
        self.poll()
        GLib.timeout_add(800, self.poll)

    def toggle(self, *_):
        if MUTE.exists():
            MUTE.unlink()
        else:
            MUTE.parent.mkdir(exist_ok=True, parents=True)
            MUTE.touch()

    def notify(self, changes):
        if not changes or MUTE.exists():
            return
        for row in changes:
            title, body = notice(row)
            notification = self.notifications.get(row.key)
            args = (title, GLib.markup_escape_text(body), "utilities-terminal")
            if notification is None:
                notification = Notify.Notification.new(*args)
                self.notifications[row.key] = notification
            else:
                notification.update(*args)
            notification.set_timeout(5000)
            notification.set_hint("transient", GLib.Variant("b", True))
            try:
                notification.show()
            except GLib.Error as e:
                logging.getLogger(__name__).warning("Notification: %s", e)
        while len(self.notifications) > 48:
            del self.notifications[next(iter(self.notifications))]

    def set_skill(self, item, name):
        switches.toggle(name, item.get_active())
        self.tray.set_label(self.current_label(), "")
        GLib.idle_add(self.refresh_menu)

    def refresh_menu(self):
        self.selection = None
        self.poll()
        return False

    def clear_all(self):
        switches.save([])
        GLib.idle_add(self.refresh_menu)

    def current_label(self):
        base = headline(self.last) if isinstance(self.last, list) else "T3 暂不可用"
        return base + "   │   " + switches.label()

    def skill_switch(self, menu, name, enabled):
        item = Gtk.CheckMenuItem.new_with_label(name)
        item.set_active(name in enabled)
        item.connect("toggled", self.set_skill, name)
        menu.append(item)

    def review(self, home):
        env = dict(os.environ, CODEX_HOME=str(home))
        exe = shutil.which("codex")
        subprocess.Popen(
            [
                "gnome-terminal",
                "--working-directory=" + str(Path.home()),
                "--",
                "env",
                "CODEX_HOME=" + str(home),
                str(exe),
            ],
            env=env,
        )

    def controls(self):
        enabled = switches.selected()
        line(self.menu, f"每轮自动请求   ·   已选 {len(enabled)}   ·   下轮生效")
        pinned = enabled[:3]
        for name in pinned:
            if name in self.entries:
                self.skill_switch(self.menu, name, enabled)
        groups = {}
        for name, (group, path) in sorted(self.entries.items()):
            if group == "插件缓存" and name.startswith("openai-templates:"):
                group = "模板缓存"
            groups.setdefault(group, []).append(name)
        for group in ["个人", "系统", "插件缓存", "模板缓存"]:
            names = groups.get(group, [])
            if not names:
                continue
            count = sum(n in enabled for n in names)
            parent = Gtk.MenuItem.new_with_label(
                f"{group}技能    {count} / {len(names)}"
            )
            submenu = Gtk.Menu()
            for name in names:
                self.skill_switch(submenu, name, enabled)
            submenu.show_all()
            parent.set_submenu(submenu)
            self.menu.append(parent)
        for name in enabled:
            if name not in self.entries:
                line(self.menu, "文件缺失  ·  " + name)
        if enabled:
            line(self.menu, "全部关闭", self.clear_all)
        if shutil.which("gnome-terminal") and shutil.which("codex"):
            review = Gtk.MenuItem.new_with_label("Codex 钩子审核…")
            profiles = Gtk.Menu()
            line(profiles, "打开终端后输入 /hooks")
            line(profiles, "查看 UserPromptSubmit 下的 hud_switch.py")
            separator(profiles)
            line(profiles, "默认 Codex", lambda: self.review(Path.home() / ".codex"))
            for home in sorted(
                (Path.home() / ".t3/userdata/providers/codex").glob("*/shadow")
            ):
                line(profiles, home.parent.name, lambda p=home: self.review(p))
            profiles.show_all()
            review.set_submenu(profiles)
            self.menu.append(review)
        separator(self.menu)

    def rebuild(self, rows, error):
        for child in self.menu.get_children():
            self.menu.remove(child)
        self.controls()
        if error:
            line(self.menu, "暂时读不到 T3 数据，正在重试")
        elif not rows:
            line(self.menu, "暂无会话")
        else:
            live = [x for x in rows if x.live]
            recent = [x for x in rows if not x.live]
            line(self.menu, f"Skill HUD    ·    {len(live)} 个进行中")
            for x in (live or recent[:1])[:4]:
                line(
                    self.menu,
                    shorten(f"{x.project}    {x.agent}   {x.model}    {x.state}", 64),
                )
                for name, src in list(x.evidence.items())[:5]:
                    line(self.menu, f"   {src}     {shorten(name, 44)}")
                if not x.evidence:
                    line(self.menu, "   未检测到 Skill")
            separator(self.menu)
            parent = Gtk.MenuItem.new_with_label("最近各轮   ·   技能与用量")
            history = Gtk.Menu()
            parent.set_submenu(history)
            self.menu.append(parent)
            for x in rows:
                item = Gtk.MenuItem.new_with_label(
                    f"{x.clock}   {shorten(x.project, 14)}   {x.agent}   {x.state}"
                )
                detail = Gtk.Menu()
                line(detail, x.model or x.agent)
                line(detail, x.summary())
                separator(detail)
                if x.evidence:
                    for name, source in x.evidence.items():
                        line(detail, f"{source}    {name}")
                else:
                    line(detail, "暂无技能记录")
                detail.show_all()
                item.set_submenu(detail)
                history.append(item)
            history.show_all()
            line(self.menu, "本轮用量含缓存输入，按 Codex 日志累计")
        separator(self.menu)
        switch = Gtk.CheckMenuItem.new_with_label("每轮开始、技能变化和任务提醒")
        switch.set_active(not MUTE.exists())
        switch.connect("toggled", self.toggle)
        self.menu.append(switch)
        line(self.menu, "退出状态栏", Gtk.main_quit)
        self.menu.show_all()

    def poll(self):
        try:
            rows, changes = self.monitor.poll()
            self.notify(changes)
            error = False
        except (
            sqlite3.Error,
            OSError,
            ValueError,
            KeyError,
            TypeError,
            GLib.Error,
        ) as exc:
            if self.last != "error":
                logging.getLogger(__name__).error(
                    "T3 unavailable: %s", type(exc).__name__
                )
            rows, error = [], True
        if time.monotonic() >= self.refresh_at:
            entries = switches.catalog()
            if entries != self.entries:
                self.entries = entries
                self.selection = None
            self.refresh_at = time.monotonic() + 15
        selection = switches.selected()
        state = "error" if error else tone(rows)
        current = "error" if error else rows
        if self.selection != selection or current != self.last:
            previous = self.last
            self.last = current
            label = self.current_label()
            self.tray.set_label(label, "")
            if state != self.icon:
                self.tray.set_icon_full(str(ROOT / (state + ".svg")), label)
                self.icon = state

            def visible(data):
                return (
                    [(r.key, r.state, r.agent, r.model, r.evidence) for r in data]
                    if isinstance(data, list)
                    else data
                )

            if self.selection != selection or visible(previous) != visible(current):
                self.rebuild(rows, error)
            self.selection = selection
        return True


if __name__ == "__main__":
    GLib.set_prgname("t3-agent-status")
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, Gtk.main_quit)
    bar = StatusBar()
    Gtk.main()
    bar.tray.set_status(Panel.IndicatorStatus.PASSIVE)
    Notify.uninit()
