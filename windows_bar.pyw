"""Python 3.10+ with Tk. Run with pythonw.exe on Windows."""

import sqlite3
import sys

if sys.platform == "win32":
    import ctypes

    api = ctypes.WinDLL("kernel32", use_last_error=True)
    api.CreateMutexW.restype = ctypes.c_void_p
    mutex = api.CreateMutexW(None, False, "Local\\T3SkillHUD")
    if ctypes.get_last_error() == 183:
        sys.exit()
    ctypes.windll.user32.SetProcessDPIAware()
import tkinter as tk
from pathlib import Path

import hud_switch as switches
from t3_status import Monitor, headline, notice, tone

root = tk.Tk()
root.overrideredirect(True)
root.attributes("-topmost", True)
root.geometry(f"+{max(0, root.winfo_screenwidth() - 510)}+40")
bg = "#14202c"
bar = tk.Label(
    root,
    text="T3 …",
    bg=bg,
    fg="white",
    font=("Microsoft YaHei UI", 10, "bold"),
    padx=12,
    pady=6,
    cursor="hand2",
)
bar.pack()
monitor = Monitor()
muted = Path.home() / ".config/skill-hud/muted"
silent = tk.BooleanVar(value=muted.exists())


def mute():
    if silent.get():
        muted.parent.mkdir(exist_ok=True, parents=True)
        muted.touch()
    else:
        muted.unlink(missing_ok=True)


details = tk.Toplevel(root)
details.withdraw()
details.title("T3 Code  |  最近各轮")
details.protocol("WM_DELETE_WINDOW", details.withdraw)
details.attributes("-topmost", True)
view = tk.Text(
    details,
    width=66,
    height=22,
    wrap="word",
    bg=bg,
    fg="#dfebf4",
    padx=16,
    pady=12,
    font=("Microsoft YaHei UI", 10),
    relief="flat",
)
view.pack(expand=True, fill="both")


def show():
    details.deiconify()
    details.lift()


menu = tk.Menu(root, tearoff=False)
menu.add_command(label="最近各轮", command=show)
menu.add_checkbutton(label="静音", variable=silent, command=mute)
menu.add_command(label="退出", command=root.destroy)
variables = []


def popup(e):
    for submenu in list(menu.winfo_children()):
        submenu.destroy()
    menu.delete(0, "end")
    variables.clear()
    enabled = switches.selected()
    menu.add_command(
        label=f"每轮自动请求  ·  已选 {len(enabled)}  ·  下轮生效", state="disabled"
    )
    groups = {}

    def add(target, name):
        flag = tk.BooleanVar(value=name in enabled)
        variables.append(flag)
        target.add_checkbutton(
            label=name, variable=flag, command=lambda: switches.toggle(name, flag.get())
        )

    entries = switches.catalog()
    for name in enabled[:3]:
        if name in entries:
            add(menu, name)
    for name, (group, _) in sorted(entries.items()):
        if name.startswith("openai-templates:"):
            group = "模板缓存"
        if group not in groups:
            groups[group] = tk.Menu(menu, tearoff=False)
            menu.add_cascade(label=group + "技能", menu=groups[group])
        add(groups[group], name)
    if enabled:
        menu.add_command(label="全部关闭", command=lambda: switches.save([]))
    menu.add_separator()
    menu.add_command(label="最近各轮", command=show)
    menu.add_checkbutton(label="静音", variable=silent, command=mute)
    menu.add_command(label="退出", command=root.destroy)
    try:
        menu.tk_popup(e.x_root, e.y_root)
    finally:
        menu.grab_release()


bar.bind("<Button-3>", popup)


def drag(e):
    x = max(0, min(e.x_root - bar.dx, root.winfo_screenwidth() - root.winfo_width()))
    y = max(0, min(e.y_root - bar.dy, root.winfo_screenheight() - root.winfo_height()))
    root.geometry(f"+{x}+{y}")
    bar.moved = True


def start(e):
    bar.dx, bar.dy, bar.moved = e.x, e.y, False


bar.bind("<Button-1>", start)
bar.bind("<B1-Motion>", drag)
bar.bind("<ButtonRelease-1>", lambda e: None if bar.moved else show())

popups = {}
toast = tk.Toplevel(root)
toast.withdraw()
toast.overrideredirect(True)
toast.attributes("-topmost", True)
card = tk.Label(
    toast,
    bg=bg,
    fg="white",
    padx=20,
    pady=14,
    justify="left",
    font=("Microsoft YaHei UI", 10),
    wraplength=420,
)
card.pack()
timer = None


def close_toast():
    global timer
    toast.withdraw()
    popups.clear()
    timer = None


def refresh_toast():
    global timer
    if timer is not None:
        root.after_cancel(timer)
    card.config(text="\n\n".join(list(popups.values())[-4:]))
    toast.update_idletasks()
    x = max(0, min(root.winfo_x(), root.winfo_screenwidth() - toast.winfo_reqwidth()))
    y = root.winfo_y() + root.winfo_height() + 6
    if y + toast.winfo_reqheight() > root.winfo_screenheight():
        y = max(0, root.winfo_y() - toast.winfo_reqheight() - 6)
    toast.geometry(f"+{x}+{y}")
    toast.deiconify()
    toast.lift()
    timer = root.after(5000, close_toast)


def poll():
    try:
        rows, changes = monitor.poll()
        color = {
            "active": "#5cdecf",
            "idle": "#b5c5d4",
            "error": "#ff8888",
            "attention": "#ffbf66",
        }[tone(rows)]
        label = headline(rows) + "   │   " + switches.label()
        body = (
            "\n\n".join(
                f"{r.clock}    {r.project}    {r.agent}  {r.model}   {r.state}\n{r.details()}\n{r.summary()}"
                for r in rows
            )
            or "暂无会话"
        )
        if changes and not silent.get():
            for row in changes:
                popups[row.key] = "\n".join(notice(row))
            refresh_toast()
    except (
        sqlite3.Error,
        OSError,
        ValueError,
        KeyError,
        TypeError,
        tk.TclError,
    ) as err:
        color, label, body = (
            "#ff8888",
            "T3 暂不可用",
            f"{type(err).__name__}   请核对数据库路径和版本，正在重试",
        )
    bar.config(text=label, fg=color)
    root.update_idletasks()
    if root.winfo_x() + root.winfo_reqwidth() > root.winfo_screenwidth():
        root.geometry(
            f"+{max(0, root.winfo_screenwidth() - root.winfo_reqwidth())}+{max(0, root.winfo_y())}"
        )
    if view.get("1.0", "end-1c") != body:
        pos = view.yview()[0]
        view.config(state="normal")
        view.delete("1.0", "end")
        view.insert("1.0", body)
        view.yview_moveto(pos)
        view.config(state="disabled")
    root.after(800, poll)


poll()
root.mainloop()
