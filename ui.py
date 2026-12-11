"""Read-only Tkinter viewer for Kibo snapshot files (standard library only)."""

from __future__ import annotations

import argparse
from datetime import datetime
import math
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, ttk
from typing import Any

from core import demo_snapshot, load_snapshot


BG = "#10151f"
PANEL = "#182131"
PANEL_ALT = "#202c40"
TEXT = "#e8edf7"
MUTED = "#9aaac2"
GRID = "#34445c"
ACCENT = "#65dfc5"
STATUS = {
    "live": ("实时快照", ACCENT),
    "stale": ("数据已过期", "#efbd71"),
    "loading": ("场景加载中", "#8eb9ff"),
    "disconnected": ("未连接", MUTED),
    "invalid": ("数据无效", "#ff929c"),
    "demo": ("演示数据", "#c3a0ff"),
}


def number(value: Any) -> float | None:
    """Reject nonfinite or malformed values before drawing."""
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return result if math.isfinite(result) else None


def metric(value: Any, suffix: str = "", signed: bool = False) -> str:
    result = number(value)
    if result is None:
        return "—"
    return f"{result:+.1f}{suffix}" if signed else f"{result:.1f}{suffix}"


def bearing_label(value: Any) -> str:
    degrees = number(value)
    if degrees is None:
        return "—"
    degrees %= 360
    direction = ("北", "东北", "东", "东南", "南", "西南", "西", "西北")
    return f"{direction[int((degrees + 22.5) // 45) % 8]} {degrees:.0f}°"


def timestamp_label(value: Any) -> str:
    if value is None or value == "":
        return "—"
    try:
        if isinstance(value, (int, float)):
            stamp = datetime.fromtimestamp(value).astimezone()
        elif isinstance(value, datetime):
            stamp = value.astimezone()
        else:
            stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            stamp = stamp.astimezone()
        return stamp.strftime("%Y-%m-%d %H:%M:%S %z")
    except (ValueError, TypeError, OverflowError, OSError):
        return str(value)[:80]


class KiboViewer:
    """A file consumer only: no game process attachment or game-file writes."""

    def __init__(self, root: tk.Tk, source: str = "") -> None:
        self.root = root
        self.root.title("奇波雷达 · 快照查看器")
        self.root.geometry("1180x740")
        self.root.minsize(940, 620)
        self.root.configure(bg=BG)
        self.source = tk.StringVar(value=source)
        self.demo = tk.BooleanVar(value=False)
        self.paused = tk.BooleanVar(value=False)
        self.radius = tk.StringVar(value="自动")
        self.snapshot: dict[str, Any] = {}
        self.target_rows: dict[str, dict[str, Any]] = {}
        self.selected_id: str | None = None
        self.timer: str | None = None
        self._configure_styles()
        self._build()
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.bind("<F5>", lambda _event: self.refresh(manual=True))
        self.root.after_idle(self._tick)

    def _configure_styles(self) -> None:
        self.root.option_add("*Font", ("Microsoft YaHei UI", 10))
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure("TFrame", background=BG)
        style.configure("Panel.TFrame", background=PANEL)
        style.configure("TLabel", background=BG, foreground=TEXT)
        style.configure("Muted.TLabel", background=BG, foreground=MUTED)
        style.configure("Panel.TLabel", background=PANEL, foreground=TEXT)
        style.configure("PanelMuted.TLabel", background=PANEL, foreground=MUTED)
        style.configure("TButton", background=PANEL_ALT, foreground=TEXT,
                        borderwidth=0, padding=(12, 8), focusthickness=1,
                        focuscolor=ACCENT)
        style.map("TButton", background=[("active", "#31415b"),
                                        ("disabled", PANEL)],
                  foreground=[("disabled", "#61728b")])
        style.configure("TCheckbutton", background=BG, foreground=TEXT,
                        indicatorbackground=PANEL_ALT, padding=(5, 7))
        style.map("TCheckbutton", background=[("active", BG)],
                  indicatorbackground=[("selected", "#3e8f83")])
        style.configure("TEntry", fieldbackground=PANEL_ALT, foreground=TEXT,
                        insertcolor=TEXT, padding=7)
        style.configure("TCombobox", fieldbackground=PANEL_ALT,
                        background=PANEL_ALT, foreground=TEXT, arrowcolor=TEXT,
                        padding=5)
        style.map("TCombobox", fieldbackground=[("readonly", PANEL_ALT)],
                  foreground=[("readonly", TEXT)])
        self.root.option_add("*TCombobox*Listbox.background", PANEL_ALT)
        self.root.option_add("*TCombobox*Listbox.foreground", TEXT)
        self.root.option_add("*TCombobox*Listbox.selectBackground", "#355b70")
        style.configure("Treeview", background=PANEL, fieldbackground=PANEL,
                        foreground=TEXT, rowheight=31, borderwidth=0)
        style.configure("Treeview.Heading", background=PANEL_ALT,
                        foreground=MUTED, borderwidth=0, padding=(6, 9))
        style.map("Treeview", background=[("selected", "#30566b")],
                  foreground=[("selected", "#ffffff")])
        style.map("Treeview.Heading", background=[("active", "#31415b")])
        style.configure("Vertical.TScrollbar", background=PANEL_ALT,
                        troughcolor=PANEL, arrowcolor=MUTED, borderwidth=0)
        style.configure("Horizontal.TScrollbar", background=PANEL_ALT,
                        troughcolor=PANEL, arrowcolor=MUTED, borderwidth=0)

    def _build(self) -> None:
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(3, weight=1)
        header = ttk.Frame(self.root, padding=(22, 18, 22, 10))
        header.grid(row=0, column=0, sticky="ew")
        ttk.Label(header, text="奇波雷达", font=("Microsoft YaHei UI", 20, "bold")).pack(side="left")
        ttk.Label(header, text="本地快照 · 只读查看", style="Muted.TLabel").pack(side="left", padx=18, pady=(7, 0))

        controls = ttk.Frame(self.root, padding=(22, 0, 22, 12))
        controls.grid(row=1, column=0, sticky="ew")
        controls.columnconfigure(0, weight=1)
        self.path_entry = ttk.Entry(controls, textvariable=self.source)
        self.path_entry.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        self.path_entry.bind("<Return>", lambda _event: self._source_changed())
        ttk.Button(controls, text="选择状态目录", command=self.choose_directory).grid(row=0, column=1, padx=(0, 8))
        ttk.Button(controls, text="选择快照文件", command=self.choose_file).grid(row=0, column=2, padx=(0, 8))
        ttk.Button(controls, text="刷新 F5", command=lambda: self.refresh(manual=True)).grid(row=0, column=3)
        toggles = ttk.Frame(controls)
        toggles.grid(row=1, column=0, columnspan=4, sticky="ew", pady=(7, 0))
        ttk.Checkbutton(toggles, text="演示模式", variable=self.demo,
                        command=self._mode_changed).pack(side="left")
        ttk.Checkbutton(toggles, text="暂停显示", variable=self.paused,
                        command=self._pause_changed).pack(side="left", padx=(16, 0))
        ttk.Label(toggles, text="每秒读取一次；不会修改游戏或快照。",
                  style="Muted.TLabel").pack(side="right")

        status_panel = ttk.Frame(self.root, style="Panel.TFrame", padding=(16, 12))
        status_panel.grid(row=2, column=0, sticky="ew", padx=22, pady=(0, 14))
        status_panel.columnconfigure(1, weight=1)
        self.status_label = tk.Label(status_panel, text="● 未连接", bg=PANEL,
                                     fg=MUTED, anchor="w",
                                     font=("Microsoft YaHei UI", 12, "bold"))
        self.status_label.grid(row=0, column=0, sticky="nw", padx=(20, 24))
        self.message_label = ttk.Label(status_panel, style="Panel.TLabel", text="请选择状态目录或 snapshot.json。", wraplength=850)
        self.message_label.grid(row=0, column=1, sticky="ew")
        self.meta_label = ttk.Label(status_panel, style="PanelMuted.TLabel", text="更新时间 —    场景 —    会话 —")
        self.meta_label.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 0), padx=(20, 0))

        content = ttk.Frame(self.root)
        content.grid(row=3, column=0, sticky="nsew", padx=22)
        content.columnconfigure(0, weight=0, minsize=300)
        content.columnconfigure(1, weight=1)
        content.rowconfigure(0, weight=1)

        radar_panel = ttk.Frame(content, style="Panel.TFrame", padding=14)
        radar_panel.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
        radar_panel.columnconfigure(0, weight=1)
        radar_panel.rowconfigure(1, weight=1)
        radar_controls = ttk.Frame(radar_panel, style="Panel.TFrame")
        radar_controls.grid(row=0, column=0, sticky="ew")
        ttk.Label(radar_controls, text="平面雷达", style="Panel.TLabel",
                  font=("Microsoft YaHei UI", 11, "bold")).pack(side="left")
        radius_box = ttk.Combobox(radar_controls, textvariable=self.radius,
                                 values=("自动", "50 m", "100 m", "250 m", "500 m", "1000 m", "5000 m"),
                                 state="readonly", width=9)
        radius_box.pack(side="right")
        radius_box.bind("<<ComboboxSelected>>", lambda _event: self._draw_radar())
        self.canvas = tk.Canvas(radar_panel, width=300, height=330,
                                background=PANEL, highlightthickness=0)
        self.canvas.grid(row=1, column=0, sticky="nsew", pady=(8, 0))
        self.canvas.bind("<Configure>", lambda _event: self._draw_radar())
        self.canvas.bind("<Button-1>", self._radar_click)
        self.radar_note = ttk.Label(radar_panel, text="上方 +Z / 右方 +X\n方位基于世界坐标轴，不代表角色朝向。",
                                    style="PanelMuted.TLabel", wraplength=290, justify="left")
        self.radar_note.grid(row=2, column=0, sticky="ew", pady=(6, 0))
        self.player_label = ttk.Label(radar_panel, text="玩家坐标\nX —   Y —   Z —",
                                     style="PanelMuted.TLabel", wraplength=290, justify="left")
        self.player_label.grid(row=3, column=0, sticky="ew", pady=(14, 0))

        list_panel = ttk.Frame(content, style="Panel.TFrame", padding=(14, 14, 14, 10))
        list_panel.grid(row=0, column=1, sticky="nsew")
        list_panel.columnconfigure(0, weight=1)
        list_panel.rowconfigure(1, weight=1)
        self.count_label = ttk.Label(list_panel, text="目标 0", style="Panel.TLabel",
                                    font=("Microsoft YaHei UI", 11, "bold"))
        self.count_label.grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 12))
        columns = ("id", "distance", "bearing", "height", "x", "y", "z")
        self.tree = ttk.Treeview(list_panel, columns=columns, show="headings",
                                selectmode="browse")
        for key, title, width in (
            ("id", "目标 ID", 150), ("distance", "距离 / m", 80),
            ("bearing", "方位", 100), ("height", "高差 / m", 80),
            ("x", "X", 80), ("y", "Y", 80), ("z", "Z", 80),
        ):
            self.tree.heading(key, text=title)
            self.tree.column(key, width=width, minwidth=60,
                             anchor="w" if key == "id" else "e", stretch=(key == "id"))
        self.tree.grid(row=1, column=0, sticky="nsew")
        scrollbar_y = ttk.Scrollbar(list_panel, orient="vertical", command=self.tree.yview)
        scrollbar_y.grid(row=1, column=1, sticky="ns")
        scrollbar_x = ttk.Scrollbar(list_panel, orient="horizontal", command=self.tree.xview)
        scrollbar_x.grid(row=2, column=0, sticky="ew")
        self.tree.configure(yscrollcommand=scrollbar_y.set, xscrollcommand=scrollbar_x.set)
        self.tree.tag_configure("even", background=PANEL)
        self.tree.tag_configure("odd", background="#1c2739")
        self.tree.tag_configure("stale", foreground="#a3aab7")
        self.tree.tag_configure("demo", foreground="#d2b9ff")
        self.tree.bind("<<TreeviewSelect>>", self._selection_changed)
        self.detail_label = ttk.Label(list_panel, text="仅显示快照提供的目标；不推测名称、存活状态或全图覆盖。",
                                     style="PanelMuted.TLabel", wraplength=620)
        self.detail_label.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        self.footer_label = ttk.Label(self.root,
                                     text="等待数据源。演示模式默认关闭。",
                                     style="Muted.TLabel", padding=(22, 12, 22, 16), wraplength=1120)
        self.footer_label.grid(row=4, column=0, sticky="ew")
        for label in (self.message_label, self.meta_label, self.detail_label, self.footer_label):
            label.bind("<Configure>", self._wrap_label)

    def _wrap_label(self, event: tk.Event) -> None:
        if event.width <= 1:
            return
        padding = 48 if event.widget is self.footer_label else 4
        wrap = max(1, event.width - padding)
        if int(event.widget.cget("wraplength") or 0) != wrap:
            event.widget.configure(wraplength=wrap)

    def choose_directory(self) -> None:
        selected = filedialog.askdirectory(parent=self.root, title="选择包含 snapshot.json 的状态目录")
        if selected:
            self.source.set(selected)
            self._source_changed()

    def choose_file(self) -> None:
        selected = filedialog.askopenfilename(parent=self.root, title="选择快照文件",
                                              filetypes=[("JSON 快照", "*.json"), ("所有文件", "*.*")])
        if selected:
            self.source.set(selected)
            self._source_changed()

    def _source_changed(self) -> None:
        self.demo.set(False)
        self.paused.set(False)
        self.selected_id = None
        self.refresh()

    def _mode_changed(self) -> None:
        self.paused.set(False)
        self.selected_id = None
        self.refresh()

    def _pause_changed(self) -> None:
        if self.paused.get():
            self._render_status()
            self._draw_radar()
        else:
            self.refresh()

    def _tick(self) -> None:
        self.timer = None
        if not self.paused.get():
            self.refresh()
        self.timer = self.root.after(1000, self._tick)

    def refresh(self, manual: bool = False) -> None:
        if manual:
            self.paused.set(False)
        if self.paused.get():
            return
        try:
            if self.demo.get():
                snapshot = demo_snapshot()
                snapshot = dict(snapshot)
                snapshot["status"] = "demo"
            elif self.source.get().strip():
                snapshot = load_snapshot(str(Path(self.source.get().strip()).expanduser()))
            else:
                snapshot = {"status": "disconnected", "message": "请选择采集器的状态目录或 snapshot.json。", "targets": []}
            if not isinstance(snapshot, dict):
                raise ValueError("数据读取器未返回快照对象")
            if snapshot.get("status") not in STATUS:
                raise ValueError("快照状态无法识别")
            self.snapshot = snapshot
        except Exception as exc:
            self.snapshot = {"status": "invalid", "message": f"读取失败：{str(exc)[:220]}", "targets": []}
        self._render_status()
        self._render_targets()
        self._draw_radar()

    def _render_status(self) -> None:
        snap = self.snapshot
        status = str(snap.get("status", "disconnected"))
        label, color = STATUS.get(status, STATUS["invalid"])
        message = str(snap.get("message") or "")
        if self.paused.get():
            label, color = "显示已暂停", "#efbd71"
            message = "当前画面已冻结，不代表实时状态。取消暂停或刷新可重新读取。"
        elif status == "live":
            message = message or "正在显示近期快照；目标是否仍存在以游戏实际状态为准。"
        elif status == "stale":
            message = f"缓存快照，目标存活与位置未验证。{message}"
        elif status == "demo":
            message = "仅用于演示界面，全部为模拟数据，与当前游戏无关。"
        elif status == "loading":
            message = f"场景尚未就绪，不将旧目标视为当前目标。{message}"
        self.status_label.configure(text=f"● {label}", fg=color)
        self.message_label.configure(text=message)
        scene = str(snap.get("scene_id") or "—")[:64]
        session = str(snap.get("session_id") or "—")[:64]
        self.meta_label.configure(text=f"更新时间 {timestamp_label(snap.get('updated_at'))}    场景 {scene}    会话 {session}")
        source = str(snap.get("source_path") or self.source.get() or "尚未选择")
        if status == "demo":
            source = "演示数据 · 不读取游戏"
        tail = "  ·  采集结果已截断，列表并非完整集合。" if snap.get("truncated") else ""
        self.footer_label.configure(text=f"数据源：{source}{tail}")
        player = snap.get("player") if isinstance(snap.get("player"), dict) else {}
        self.player_label.configure(text=f"玩家坐标\nX {metric(player.get('x'))}   Y {metric(player.get('y'))}   Z {metric(player.get('z'))}")

    def _visible_targets(self) -> list[dict[str, Any]]:
        if self.snapshot.get("status") not in ("live", "stale", "demo"):
            return []
        raw = self.snapshot.get("targets")
        return [item for item in raw if isinstance(item, dict)] if isinstance(raw, list) else []

    def _render_targets(self) -> None:
        targets = self._visible_targets()
        selected_iid = None
        self.tree.delete(*self.tree.get_children())
        self.target_rows = {}
        status = self.snapshot.get("status")
        for index, target in enumerate(targets):
            iid = f"target-{index}"
            tags = ["odd" if index % 2 else "even"]
            if status in ("stale", "demo"):
                tags.append(str(status))
            target_id = str(target.get("id", "—"))
            self.tree.insert("", "end", iid=iid, values=(
                target_id, metric(target.get("distance")), bearing_label(target.get("bearing")),
                metric(target.get("height_delta"), signed=True),
                metric(target.get("x")), metric(target.get("y")), metric(target.get("z")),
            ), tags=tuple(tags))
            self.target_rows[iid] = target
            if self.selected_id == target_id:
                selected_iid = iid
        qualifiers = {"demo": " · 演示", "stale": " · 过期缓存"}
        label = f"目标 {len(targets)}{qualifiers.get(str(status), '')}"
        if self.snapshot.get("truncated"):
            label += " · 结果已截断"
        self.count_label.configure(text=label)
        if selected_iid:
            self.tree.selection_set(selected_iid)
        else:
            self.selected_id = None
            self.detail_label.configure(text="仅显示快照提供的目标；不推测名称、存活状态或全图覆盖。")

    def _selection_changed(self, _event: Any = None) -> None:
        selection = self.tree.selection()
        target = self.target_rows.get(selection[0]) if selection else None
        if target:
            self.selected_id = str(target.get("id", "—"))
            self.detail_label.configure(text=f"已选 ID：{self.selected_id}    距离 {metric(target.get('distance'), ' m')}    高差 {metric(target.get('height_delta'), ' m', signed=True)}")
        self._draw_radar()

    def _radar_click(self, event: tk.Event) -> None:
        nearest = self.canvas.find_closest(event.x, event.y)
        if not nearest:
            return
        tags = self.canvas.gettags(nearest[0])
        for tag in tags:
            if tag.startswith("target-") and tag in self.target_rows:
                self.tree.selection_set(tag)
                self.tree.see(tag)
                return

    def _draw_radar(self) -> None:
        canvas = self.canvas
        canvas.delete("all")
        width, height = max(1, canvas.winfo_width()), max(1, canvas.winfo_height())
        cx, cy = width / 2, height / 2
        drawing_radius = max(20, min(width, height) / 2 - 34)
        targets = self._visible_targets()
        player = self.snapshot.get("player") if isinstance(self.snapshot.get("player"), dict) else {}
        px, pz = number(player.get("x")), number(player.get("z"))
        valid: list[tuple[str, dict[str, Any], float, float]] = []
        if px is not None and pz is not None:
            for iid, target in self.target_rows.items():
                tx, tz = number(target.get("x")), number(target.get("z"))
                if tx is not None and tz is not None:
                    valid.append((iid, target, tx - px, tz - pz))
        if self.radius.get() == "自动":
            furthest = max((math.hypot(dx, dz) for _, _, dx, dz in valid), default=0)
            candidates = (50, 100, 250, 500, 1000, 2500, 5000, 10000)
            range_m = next((value for value in candidates if value >= furthest * 1.1),
                           max(50, math.ceil(furthest / 1000) * 1000))
        else:
            range_m = number(self.radius.get().split()[0]) or 100
        for scale in (0.25, 0.5, 0.75, 1.0):
            radius_px = drawing_radius * scale
            canvas.create_oval(cx - radius_px, cy - radius_px, cx + radius_px,
                               cy + radius_px, outline=GRID, dash=(2, 4) if scale < 1 else ())
        canvas.create_line(cx - drawing_radius, cy, cx + drawing_radius, cy, fill=GRID)
        canvas.create_line(cx, cy - drawing_radius, cx, cy + drawing_radius, fill=GRID)
        canvas.create_text(cx, cy - drawing_radius - 18, text="+Z / 北", fill=MUTED, font=("Microsoft YaHei UI", 9))
        canvas.create_text(cx + drawing_radius + 14, cy, text="+X", fill=MUTED, font=("Microsoft YaHei UI", 8))
        canvas.create_text(cx, cy + drawing_radius + 18, text=f"半径 {range_m:g} m", fill=MUTED, font=("Microsoft YaHei UI", 9))
        if px is not None and pz is not None:
            canvas.create_oval(cx - 5, cy - 5, cx + 5, cy + 5, fill=TEXT, outline=PANEL, width=2)
        status = str(self.snapshot.get("status", "disconnected"))
        dot_color = STATUS.get(status, STATUS["invalid"])[1]
        outside = 0
        for iid, target, dx, dz in valid:
            if math.hypot(dx, dz) > range_m:
                outside += 1
                continue
            x, y = cx + dx / range_m * drawing_radius, cy - dz / range_m * drawing_radius
            selected = str(target.get("id", "—")) == self.selected_id
            size = 5 if selected else 3.5
            if selected:
                canvas.create_oval(x - 9, y - 9, x + 9, y + 9,
                                   outline=TEXT, width=1, tags=(iid,))
            canvas.create_oval(x - size, y - size, x + size, y + size,
                               fill=dot_color, outline=PANEL, tags=(iid,))
        banner = ""
        if self.paused.get():
            banner = "画面已暂停 · 非实时"
        elif status == "demo":
            banner = "演示 · 模拟目标"
        elif status == "stale":
            banner = "过期缓存 · 位置未验证"
        elif status not in ("live",):
            banner = STATUS.get(status, STATUS["invalid"])[0]
        elif px is None or pz is None:
            banner = "等待玩家坐标"
        elif not targets:
            banner = "本次快照没有目标"
        elif not valid:
            banner = "目标坐标不可用"
        if banner:
            canvas.create_rectangle(8, 6, width - 8, 30, fill=PANEL_ALT, outline="")
            canvas.create_text(cx, 18, text=banner, fill=dot_color,
                               font=("Microsoft YaHei UI", 9, "bold"))
        extra = f"\n{outside} 个目标超出当前雷达半径，仍在列表中。" if outside else ""
        self.radar_note.configure(text="上方 +Z / 右方 +X\n方位基于世界坐标轴，不代表角色朝向。" + extra)

    def close(self) -> None:
        if self.timer is not None:
            self.root.after_cancel(self.timer)
            self.timer = None
        self.root.destroy()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="只读查看本地奇波快照，不连接或修改游戏。")
    parser.add_argument("--path", default="", help="状态目录或 snapshot.json 的路径")
    parser.add_argument("--demo", action="store_true", help="启动时显示明确标记的模拟数据；默认关闭")
    args = parser.parse_args(argv)
    root = tk.Tk()
    viewer = KiboViewer(root, args.path)
    if args.demo:
        viewer.demo.set(True)
        viewer._mode_changed()
    root.mainloop()


if __name__ == "__main__":
    main()
