"""XCSE - Xbox Cloud Save Editor desktop interface (Tkinter).

Graphite background, Xbox-inspired green, aggressive red actions, metallic gold
branding, a custom glitch emblem drawn on a canvas and the Dagger Development
Team copyright. Version 24.0.6.
"""
from __future__ import annotations

import datetime
import json
import os
import subprocess
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

from . import (APP_COPYRIGHT, APP_NAME, APP_PUBLISHER, APP_SHORT_NAME, APP_TAGLINE,
               APP_VERSION)
from . import corvette_optimizer
from . import save_editor as save_edit
from .app_logging import get_logger, log_event, redact
from .cloud_sync import (describe_error, inspect_cloud_backend, sync_checklist, validate_target)
from .core import (BackupError, backup_store, export_store_zip, human_size, list_backups, load_settings,
                   recover_interrupted_operations, restore_backup, save_settings, scan_local_saves,
                   verify_backup)
from .json_editor import (JsonValidationError, changed_line_numbers, compare_texts, compact_json_text,
                          find_matches, format_json_text, load_json, parse_json_text, replace_all,
                          safe_save_json_text, tree_rows, validate_json_text)
from .nms_cloud import save_codec

# --------------------------------------------------------------------------- #
# Brand theme
# --------------------------------------------------------------------------- #
BG = "#080a0d"
BG_HEADER = "#0b1116"
PANEL = "#111820"
PANEL2 = "#18232e"
PANEL3 = "#20303d"
FG = "#f2f5f7"
MUTED = "#93a3b1"
FAINT = "#5d6e7c"
GREEN = "#77ef9a"
GREEN_DARK = "#1c4029"
GREEN_HOVER = "#27593a"
RED = "#e12d39"
RED_HOVER = "#fa4651"
RED_DARK = "#7d1a22"
GOLD = "#e0b64c"
GOLD_DARK = "#3a2f14"
CYAN = "#55c8ff"
LINE = "#22303c"
WHITE = "#ffffff"

UI_FONT = "Segoe UI" if os.name == "nt" else "Helvetica"
MONO_FONT = "Consolas" if os.name == "nt" else "Courier"

APP_TITLE = f"{APP_NAME}  \u2022  v{APP_VERSION}"


def _font(size: int = 10, bold: bool = False) -> tuple:
    return (UI_FONT, size, "bold" if bold else "normal")


def _mono(size: int = 10) -> tuple:
    return (MONO_FONT, size)


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP_TITLE)
        self.geometry("1360x880")
        self.minsize(1120, 720)
        self.configure(bg=BG)
        self._logger = get_logger()
        self.settings = load_settings()

        self.entries: list[dict] = []
        self.all_entries: list[dict] = []
        self.backups: list[dict] = []
        self.selected_file: Path | None = None
        self.current_baseline = ""
        self._editor_after = None
        self._editor_dirty = False
        self._editor_find_matches: list[dict] = []
        self._editor_find_pos = -1
        self._save_meta: dict | None = None
        self._editor_mode = "graphical"
        self._nmse_download_folder: Path | None = None
        self._graph_sections: list[dict] = []
        self._graph_game = ""
        self._graph_section_id = "overview"
        self._graph_fields: list[dict] = []
        self._graph_record_index = 0
        self._graph_inventory_index = 0
        self._graph_slot_index = 0
        self._graph_undo: list[str] = []
        self._graph_redo: list[str] = []
        self._node_pointer = ""
        self._node_rows: dict[str, dict] = {}
        self.cloud_busy = False
        self.games: list[dict] = []
        self.nms_report = None
        self.nms_scan_folder: Path | None = None
        self.settlement_report = None
        self.settlement_folder: Path | None = None
        self._busy_count = 0
        self._active_page = ""
        self._anim_after = None
        self._glitch_phase = 0
        self._alive = True

        self._style()
        self._build()
        self._show_page("dashboard")
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.report_callback_exception = self._tk_error

        self.log(f"Welcome to {APP_NAME} v{APP_VERSION}. {APP_TAGLINE}.")
        self._startup_recovery()
        self._refresh_cloud_status()
        self.after(120, self._initial_load)
        self._animate_logo()

    # ------------------------------------------------------------------ #
    # Infrastructure
    # ------------------------------------------------------------------ #
    def _tk_error(self, exc_type, exc_value, exc_tb):
        text = redact(f"Unexpected interface error: {exc_type.__name__}: {exc_value}")
        log_event(text, name="xcse.gui")
        try:
            self.log(text, "error")
            messagebox.showerror("Unexpected error", text, parent=self)
        except tk.TclError:
            pass

    def _startup_recovery(self):
        try:
            messages = recover_interrupted_operations(Path(self.settings["backup_dir"]))
            for message in messages:
                self.log(message, "warn")
        except Exception as exc:
            log_event(f"Startup recovery check failed: {exc}", name="xcse.gui")

    def _initial_load(self):
        self.load_games()
        self.refresh_saves()

    def _style(self):
        s = ttk.Style(self)
        try:
            s.theme_use("clam")
        except tk.TclError:
            pass
        s.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=FG,
                    rowheight=30, borderwidth=0, font=_font(10))
        s.configure("Treeview.Heading", background=PANEL3, foreground=GREEN,
                    font=_font(9, True), relief="flat", padding=(9, 7))
        s.map("Treeview", background=[("selected", "#245137")], foreground=[("selected", WHITE)])
        s.configure("TCombobox", fieldbackground=PANEL, background=PANEL2, foreground=FG,
                    arrowcolor=GREEN, padding=6, bordercolor=LINE, lightcolor=PANEL2, darkcolor=PANEL2)
        s.map("TCombobox", fieldbackground=[("readonly", PANEL)], foreground=[("readonly", FG)],
              selectbackground=[("readonly", PANEL)], selectforeground=[("readonly", FG)],
              bordercolor=[("focus", GREEN)])
        s.configure("Vertical.TScrollbar", background=PANEL2, troughcolor=BG, arrowcolor=GREEN,
                    bordercolor=BG, lightcolor=PANEL2, darkcolor=PANEL2)
        s.configure("Horizontal.TScrollbar", background=PANEL2, troughcolor=BG, arrowcolor=GREEN,
                    bordercolor=BG, lightcolor=PANEL2, darkcolor=PANEL2)
        s.configure("Green.Horizontal.TProgressbar", troughcolor=PANEL, background=GREEN,
                    bordercolor=LINE, lightcolor=GREEN, darkcolor=GREEN, thickness=6)
        self.option_add("*TCombobox*Listbox.background", PANEL)
        self.option_add("*TCombobox*Listbox.foreground", FG)
        self.option_add("*TCombobox*Listbox.selectBackground", GREEN_DARK)
        self.option_add("*TCombobox*Listbox.selectForeground", WHITE)
        self.option_add("*TCombobox*Listbox.font", _font(10))

    def _draw_icon(self, canvas: tk.Canvas, name: str, color: str, bg: str):
        canvas.delete("all")
        canvas.configure(bg=bg)
        if name == "dashboard":
            for x, y in ((4, 4), (15, 4), (4, 15), (15, 15)):
                canvas.create_rectangle(x, y, x + 9, y + 9, outline=color, width=2)
        elif name == "saves":
            canvas.create_rectangle(4, 9, 24, 22, outline=color, width=2)
            canvas.create_line(4, 13, 24, 13, fill=color, width=2)
            canvas.create_line(9, 6, 19, 6, fill=color, width=2)
            canvas.create_line(11, 17, 17, 17, fill=color, width=2)
        elif name == "editor":
            canvas.create_line(10, 7, 5, 14, 10, 21, fill=color, width=2)
            canvas.create_line(18, 7, 23, 14, 18, 21, fill=color, width=2)
            canvas.create_line(15, 6, 13, 22, fill=color, width=2)
        elif name == "cloud":
            canvas.create_oval(5, 13, 15, 23, outline=color, width=2)
            canvas.create_oval(11, 8, 23, 20, outline=color, width=2)
            canvas.create_oval(2, 15, 11, 23, outline=color, width=2)
            canvas.create_line(6, 23, 22, 23, fill=color, width=2)
        elif name == "toolkit":
            canvas.create_oval(4, 4, 17, 17, outline=color, width=2)
            canvas.create_line(14, 14, 23, 23, fill=color, width=3)
            canvas.create_oval(8, 8, 13, 13, outline=color, width=2)
        elif name == "settlement":
            canvas.create_polygon(4, 14, 14, 5, 24, 14, fill="", outline=color, width=2)
            canvas.create_rectangle(7, 14, 21, 24, outline=color, width=2)
            canvas.create_line(14, 24, 14, 18, fill=color, width=2)
        else:
            canvas.create_oval(4, 4, 24, 24, outline=color, width=2)

    def _draw_glitch_logo(self, canvas: tk.Canvas, phase: int = 0):
        canvas.delete("all")
        shifts = ((0, 0), (2, 0), (-2, 0), (1, 1), (0, 0), (-1, 0))
        dx, dy = shifts[phase % len(shifts)]
        # glitch fragments (move slightly each phase)
        canvas.create_rectangle(4 + dx, 17, 40 + dx, 21, fill=RED, outline="")
        canvas.create_rectangle(18 - dx, 24, 58 - dx, 28, fill=GREEN, outline="")
        canvas.create_rectangle(8, 66 + dy, 50, 70 + dy, fill=GOLD, outline="")
        canvas.create_rectangle(38, 10 - dy, 66, 14 - dy, fill=CYAN, outline="")
        canvas.create_rectangle(0, 38 + dx, 9, 42 + dx, fill=RED, outline="")
        canvas.create_rectangle(63, 46, 76, 50, fill=GREEN, outline="")
        # emblem: dark orb, green rim, white X
        canvas.create_oval(12, 12, 64, 64, fill="#0f2a1c", outline=GREEN, width=2)
        canvas.create_arc(19, 19, 57, 57, start=205, extent=130, style="arc", outline="#f4fff6", width=3)
        canvas.create_arc(19, 19, 57, 57, start=25, extent=130, style="arc", outline="#f4fff6", width=3)
        canvas.create_line(22, 23, 38, 40, 54, 23, fill="#f4fff6", width=3, smooth=True)
        canvas.create_line(22, 53, 38, 38, 54, 53, fill="#f4fff6", width=3, smooth=True)
        canvas.create_rectangle(28, 7, 44, 10, fill=GOLD, outline="")

    def _animate_logo(self):
        if not self._alive:
            return
        try:
            self._glitch_phase = (self._glitch_phase + 4) % 6
            if hasattr(self, "logo_canvas"):
                self._draw_glitch_logo(self.logo_canvas, self._glitch_phase)
            self._anim_after = self.after(1400, self._animate_logo)
        except tk.TclError:
            pass

    def _button(self, parent, label, command, *, primary=False, tone=None, padx=14, pady=8, font_size=9):
        if tone is None:
            tone = "primary" if primary else "default"
        palette = {
            "primary": (RED, RED_HOVER, WHITE, RED_DARK),
            "default": (PANEL2, PANEL3, FG, LINE),
            "success": (GREEN_DARK, GREEN_HOVER, GREEN, "#2c6a45"),
            "gold": (GOLD_DARK, "#54431a", GOLD, "#6a5722"),
            "danger": (RED_DARK, RED, WHITE, RED),
            "ghost": (BG, PANEL2, MUTED, BG),
        }[tone]
        normal, hover, fg, border = palette
        b = tk.Button(parent, text=label, command=command, bg=normal, fg=fg,
                      activebackground=hover, activeforeground=WHITE, relief="flat", bd=0,
                      padx=padx, pady=pady, cursor="hand2", font=_font(font_size, True),
                      highlightthickness=1, highlightbackground=border, highlightcolor=border,
                      disabledforeground=FAINT)
        b.bind("<Enter>", lambda _e, w=b, c=hover: w.configure(bg=c) if str(w["state"]) != "disabled" else None)
        b.bind("<Leave>", lambda _e, w=b, c=normal: w.configure(bg=c) if str(w["state"]) != "disabled" else None)
        return b

    def _entry(self, parent, textvariable=None, width=30, **kw):
        return tk.Entry(parent, textvariable=textvariable, width=width, bg=PANEL, fg=FG,
                        insertbackground=GREEN, relief="flat", highlightthickness=1,
                        highlightbackground=LINE, highlightcolor=GREEN, font=_font(10), **kw)

    def _scrolled_text(self, parent, *, height=14, mono=True, **kw):
        frame = tk.Frame(parent, bg=BG)
        text = tk.Text(frame, height=height, bg="#0a0f0c" if mono else PANEL, fg="#e2f0e6" if mono else FG,
                       insertbackground=GREEN, selectbackground="#245137", selectforeground=WHITE,
                       relief="flat", highlightthickness=1, highlightbackground=LINE,
                       font=_mono(9) if mono else _font(9), wrap=kw.pop("wrap", "word"),
                       padx=8, pady=6, **kw)
        sb = ttk.Scrollbar(frame, orient="vertical", command=text.yview)
        text.configure(yscrollcommand=sb.set)
        text.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        return frame, text

    def _page_header(self, parent, title, subtitle):
        head = tk.Frame(parent, bg=BG)
        head.pack(fill="x", pady=(0, 10))
        tk.Label(head, text=title, bg=BG, fg=FG, font=_font(19, True)).pack(anchor="w")
        tk.Label(head, text=subtitle, bg=BG, fg=MUTED, font=_font(10), justify="left",
                 wraplength=1000).pack(anchor="w", pady=(2, 0))
        tk.Frame(head, bg=GREEN, height=2, width=120).pack(anchor="w", pady=(8, 0))
        return head

    # ------------------------------------------------------------------ #
    # Main window layout
    # ------------------------------------------------------------------ #
    def _build(self):
        # ---------- Header ----------
        header = tk.Frame(self, bg=BG_HEADER, height=92, highlightthickness=0)
        header.pack(fill="x", side="top")
        header.pack_propagate(False)
        self.logo_canvas = tk.Canvas(header, width=86, height=76, bg=BG_HEADER, highlightthickness=0)
        self.logo_canvas.pack(side="left", padx=(22, 10), pady=8)
        self._draw_glitch_logo(self.logo_canvas, 0)

        brand = tk.Frame(header, bg=BG_HEADER)
        brand.pack(side="left", fill="y", pady=14)
        tk.Label(brand, text=APP_SHORT_NAME, bg=BG_HEADER, fg=FG, font=_font(26, True)).pack(anchor="w")
        tk.Label(brand, text="XBOX CLOUD SAVE EDITOR", bg=BG_HEADER, fg=GREEN,
                 font=_font(9, True)).pack(anchor="w", pady=(0, 2))
        tk.Label(brand, text=APP_TAGLINE, bg=BG_HEADER, fg=MUTED, font=_font(8)).pack(anchor="w")

        right = tk.Frame(header, bg=BG_HEADER)
        right.pack(side="right", padx=22, pady=14)
        badges = tk.Frame(right, bg=BG_HEADER)
        badges.pack(anchor="e")
        tk.Label(badges, text=f"VERSION {APP_VERSION}", bg=GREEN_DARK, fg=GREEN, font=_font(11, True),
                 padx=12, pady=5, highlightthickness=1, highlightbackground=GREEN).pack(side="left", padx=(0, 8))
        tk.Label(badges, text="CLOUD: EXPERIMENTAL", bg=GOLD_DARK, fg=GOLD, font=_font(8, True),
                 padx=10, pady=5, highlightthickness=1, highlightbackground=GOLD).pack(side="left")
        tk.Label(right, text=f"{APP_PUBLISHER}   \u2022   {APP_COPYRIGHT}", bg=BG_HEADER, fg=MUTED,
                 font=_font(9)).pack(anchor="e", pady=(8, 0))

        # Tk pack has no relwidth option: place the four colour slices as fractions
        # of the bar width. The bar keeps its own height of 3 pixels.
        accent = tk.Frame(self, bg=BG_HEADER, height=3)
        accent.pack(fill="x", side="top")
        accent.pack_propagate(False)
        for color, left, width in ((GREEN, 0.00, 0.62), (RED, 0.62, 0.16),
                                   (GOLD, 0.78, 0.12), (LINE, 0.90, 0.10)):
            tk.Frame(accent, bg=color, height=3).place(relx=left, rely=0.0, relwidth=width, relheight=1.0)

        # ---------- Footer (packed before main so it always stays visible) ----------
        footer = tk.Frame(self, bg=BG_HEADER, height=42, highlightthickness=1, highlightbackground=LINE)
        footer.pack(fill="x", side="bottom")
        footer.pack_propagate(False)
        self.status_dot = tk.Canvas(footer, width=12, height=12, bg=BG_HEADER, highlightthickness=0)
        self.status_dot.pack(side="left", padx=(16, 6), pady=14)
        self._dot = self.status_dot.create_oval(1, 1, 11, 11, fill=GREEN, outline="")
        self.status = tk.StringVar(value="READY")
        tk.Label(footer, textvariable=self.status, bg=BG_HEADER, fg=GREEN, font=_font(9, True),
                 anchor="w").pack(side="left", padx=(0, 12))
        self.progress = ttk.Progressbar(footer, style="Green.Horizontal.TProgressbar", mode="indeterminate", length=150)
        self.progress.pack(side="left", padx=8, pady=16)
        self._button(footer, "OPEN BACKUP FOLDER", self.open_backup_folder, tone="ghost", padx=10, pady=5, font_size=8).pack(side="right", padx=14, pady=6)
        self._button(footer, "ABOUT", self.show_about, tone="ghost", padx=10, pady=5, font_size=8).pack(side="right", padx=2, pady=6)
        tk.Label(footer, text=f"v{APP_VERSION}   \u2022   {APP_COPYRIGHT}", bg=BG_HEADER, fg=GOLD,
                 font=_font(9, True)).pack(side="right", padx=14)

        # ---------- Main area: sidebar + pages ----------
        main = tk.Frame(self, bg=BG)
        main.pack(fill="both", expand=True)
        sidebar = tk.Frame(main, bg=BG_HEADER, width=220, highlightthickness=0)
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)
        tk.Label(sidebar, text="NAVIGATION", bg=BG_HEADER, fg=FAINT, font=_font(8, True)).pack(anchor="w", padx=18, pady=(18, 8))
        self.nav_items: dict[str, dict] = {}
        nav_defs = [
            ("dashboard", "Dashboard", "Overview and activity", "dashboard"),
            ("saves", "Save Library", "Backup, verify, restore", "saves"),
            ("editor", "Save Editor", "Graphical, raw and NMSE", "editor"),
            ("sync", "Xbox Cloud Sync", "Download and upload", "cloud"),
            ("nms", "Save Tools", "Inspect and diagnostics", "toolkit"),
            ("settlement", "Settlement Recovery", "Ownership repair", "settlement"),
        ]
        for key, label, sub, icon in nav_defs:
            self._nav_item(sidebar, key, label, sub, icon)
        tk.Frame(sidebar, bg=LINE, height=1).pack(fill="x", padx=16, pady=14)
        tk.Label(sidebar, text="XCSE keeps a SHA-256 verified backup\nbefore it changes or restores a save.",
                 bg=BG_HEADER, fg=FAINT, font=_font(8), justify="left").pack(anchor="w", padx=18)
        tk.Label(sidebar, text=f"{APP_PUBLISHER}\n{APP_COPYRIGHT}", bg=BG_HEADER, fg=GOLD,
                 font=_font(8, True), justify="left").pack(side="bottom", anchor="w", padx=18, pady=16)

        self.content = tk.Frame(main, bg=BG)
        self.content.pack(side="left", fill="both", expand=True, padx=20, pady=14)
        self.content.grid_rowconfigure(0, weight=1)
        self.content.grid_columnconfigure(0, weight=1)

        self.pages: dict[str, tk.Frame] = {}
        for key in ("dashboard", "saves", "editor", "sync", "nms", "settlement"):
            page = tk.Frame(self.content, bg=BG)
            page.grid(row=0, column=0, sticky="nsew")
            self.pages[key] = page
        self._build_dashboard(self.pages["dashboard"])
        self._build_saves(self.pages["saves"])
        self._build_editor(self.pages["editor"])
        self._build_sync(self.pages["sync"])
        self._build_nms(self.pages["nms"])
        self._build_settlement(self.pages["settlement"])

    def _nav_item(self, parent, key, label, sub, icon):
        item = tk.Frame(parent, bg=BG_HEADER, cursor="hand2")
        item.pack(fill="x", padx=10, pady=3)
        stripe = tk.Frame(item, bg=BG_HEADER, width=3)
        stripe.pack(side="left", fill="y")
        canvas = tk.Canvas(item, width=28, height=28, bg=BG_HEADER, highlightthickness=0)
        canvas.pack(side="left", padx=(12, 10), pady=8)
        text = tk.Frame(item, bg=BG_HEADER)
        text.pack(side="left", fill="x", expand=True, pady=6)
        title = tk.Label(text, text=label, bg=BG_HEADER, fg=MUTED, font=_font(10, True), anchor="w")
        title.pack(anchor="w")
        subtitle = tk.Label(text, text=sub, bg=BG_HEADER, fg=FAINT, font=_font(8), anchor="w")
        subtitle.pack(anchor="w")
        widgets = (item, stripe, canvas, text, title, subtitle)

        def paint(bg, fg, sub_fg, stripe_color, icon_color):
            for w in (item, canvas, text, title, subtitle):
                w.configure(bg=bg)
            title.configure(fg=fg)
            subtitle.configure(fg=sub_fg)
            stripe.configure(bg=stripe_color)
            self._draw_icon(canvas, icon, icon_color, bg)

        def enter(_e=None):
            if self._active_page != key:
                paint(PANEL, FG, MUTED, GREEN, GREEN)

        def leave(_e=None):
            if self._active_page != key:
                paint(BG_HEADER, MUTED, FAINT, BG_HEADER, GREEN)

        def click(_e=None):
            self._show_page(key)

        for w in widgets:
            w.bind("<Button-1>", click)
            w.bind("<Enter>", enter)
            w.bind("<Leave>", leave)
        self.nav_items[key] = {"paint": paint, "widgets": widgets}

    def _show_page(self, key):
        self._active_page = key
        for name, nav in self.nav_items.items():
            if name == key:
                nav["paint"]("#132019", GREEN, MUTED, GOLD, GREEN)
            else:
                nav["paint"](BG_HEADER, MUTED, FAINT, BG_HEADER, GREEN)
        self.pages[key].tkraise()
        if key == "dashboard":
            self._refresh_dashboard()

    # ------------------------------------------------------------------ #
    # Dashboard
    # ------------------------------------------------------------------ #
    def _build_dashboard(self, page):
        hero = tk.Frame(page, bg=PANEL, highlightthickness=1, highlightbackground=LINE)
        hero.pack(fill="x", pady=(0, 12))
        left = tk.Frame(hero, bg=PANEL)
        left.pack(side="left", fill="both", expand=True, padx=20, pady=16)
        tk.Label(left, text="COMMAND DASHBOARD", bg=PANEL, fg=FG, font=_font(20, True)).pack(anchor="w")
        tk.Label(left, text="Back up Xbox saves, edit No Man's Sky and Schedule I saves in the built-in graphical editor or NMSE, and repair stale settlement ownership. No separate editor is needed for the built-in mode.",
                 bg=PANEL, fg=MUTED, font=_font(10), wraplength=760, justify="left").pack(anchor="w", pady=(4, 6))
        tk.Label(left, text=f"{APP_NAME}   \u2022   Version {APP_VERSION}   \u2022   {APP_PUBLISHER}   \u2022   {APP_COPYRIGHT}",
                 bg=PANEL, fg=GOLD, font=_font(9, True)).pack(anchor="w")
        badge = tk.Frame(hero, bg=PANEL)
        badge.pack(side="right", padx=20, pady=16)
        tk.Label(badge, text=f"v{APP_VERSION}", bg=BG_HEADER, fg=GREEN, font=_font(22, True),
                 padx=18, pady=8, highlightthickness=1, highlightbackground=GREEN).pack()
        tk.Label(badge, text="DAGGER DEVELOPMENT TEAM", bg=PANEL, fg=GOLD, font=_font(8, True)).pack(pady=(6, 0))

        cards = tk.Frame(page, bg=BG)
        cards.pack(fill="x", pady=(0, 12))
        card_defs = [
            ("saves", "LOCAL SAVE PACKAGES", "\u2014", "Not scanned"),
            ("backups", "VERIFIED BACKUPS", "0", "SHA-256 checked"),
            ("cloud", "XBOX CLOUD SYNC", "EXPERIMENTAL", "Download / upload"),
            ("editor", "SAVE EDITOR", "READY", "NMS, Schedule I + NMSE"),
            ("nmse", "NMSE EDITOR", "NOT SET", "External editor"),
            ("settlement", "SETTLEMENT RECOVERY", "NO SCAN", "Owner diagnostics"),
        ]
        self.card_values: dict[str, tk.Label] = {}
        self.card_subs: dict[str, tk.Label] = {}
        for col, (key, title, value, sub) in enumerate(card_defs):
            cards.grid_columnconfigure(col, weight=1, uniform="cards")
            card = tk.Frame(cards, bg=PANEL, highlightthickness=1, highlightbackground=LINE)
            card.grid(row=0, column=col, sticky="nsew", padx=(0 if col == 0 else 6, 0 if col == len(card_defs) - 1 else 6))
            tk.Frame(card, bg=GREEN, height=2).pack(fill="x")
            tk.Label(card, text=title, bg=PANEL, fg=MUTED, font=_font(8, True), anchor="w").pack(fill="x", padx=14, pady=(10, 2))
            value_label = tk.Label(card, text=value, bg=PANEL, fg=GREEN, font=_font(15, True), anchor="w")
            value_label.pack(fill="x", padx=14)
            sub_label = tk.Label(card, text=sub, bg=PANEL, fg=FAINT, font=_font(8), anchor="w")
            sub_label.pack(fill="x", padx=14, pady=(2, 12))
            self.card_values[key] = value_label
            self.card_subs[key] = sub_label

        quick = tk.Frame(page, bg=BG)
        quick.pack(fill="x", pady=(0, 12))
        tk.Label(quick, text="QUICK ACTIONS", bg=BG, fg=FAINT, font=_font(8, True)).pack(side="left", padx=(0, 10))
        self._button(quick, "SCAN SAVES", self.refresh_saves, tone="success").pack(side="left", padx=(0, 6))
        self._button(quick, "BACK UP SELECTED SAVE", self._quick_backup, primary=True).pack(side="left", padx=6)
        self._button(quick, "INSPECT SETTLEMENTS", lambda: self._show_page("settlement")).pack(side="left", padx=6)
        self._button(quick, "SAVE EDITOR", lambda: self._show_page("editor")).pack(side="left", padx=6)
        self._button(quick, "NMSE EDITOR", self.open_nmse_editor_page).pack(side="left", padx=6)
        self._button(quick, "REFRESH DASHBOARD", self._refresh_dashboard, tone="ghost").pack(side="right")

        log_head = tk.Frame(page, bg=BG)
        log_head.pack(fill="x")
        tk.Label(log_head, text="ACTIVITY LOG", bg=BG, fg=FG, font=_font(11, True)).pack(side="left")
        tk.Label(log_head, text="  Credentials and tokens are removed before anything is logged.",
                 bg=BG, fg=FAINT, font=_font(8)).pack(side="left")
        self._button(log_head, "CLEAR", self._clear_log, tone="ghost", padx=10, pady=4, font_size=8).pack(side="right")
        frame, self.logbox = self._scrolled_text(page, height=12, mono=True, wrap="word")
        frame.pack(fill="both", expand=True)
        self.logbox.configure(state="disabled", undo=False)
        for tag, color in (("info", "#d7e4ea"), ("ok", GREEN), ("warn", GOLD), ("error", "#ff7d86")):
            self.logbox.tag_configure(tag, foreground=color)

    def _clear_log(self):
        self.logbox.configure(state="normal")
        self.logbox.delete("1.0", "end")
        self.logbox.configure(state="disabled")

    def _quick_backup(self):
        self._show_page("saves")
        if self.tree.selection():
            self.backup_selected()
        else:
            messagebox.showinfo("Save Library", "Select a save package in the list, then click CREATE VERIFIED BACKUP.", parent=self)

    def _refresh_dashboard(self):
        if not hasattr(self, "card_values"):
            return
        self.card_values["saves"].configure(text=str(len(self.all_entries)))
        self.card_subs["saves"].configure(text="Windows Xbox WGS packages")
        valid = sum(1 for b in self.backups if b.get("valid"))
        total = len(self.backups)
        self.card_values["backups"].configure(text=str(valid), fg=GREEN if valid else FG)
        self.card_subs["backups"].configure(text=f"{total} in library \u2022 SHA-256 checked")
        status = inspect_cloud_backend(Path(__file__).resolve().parents[1])
        if not status["ready"]:
            self.card_values["cloud"].configure(text="INCOMPLETE", fg=RED)
        elif not status["windows_available"]:
            self.card_values["cloud"].configure(text="WINDOWS ONLY", fg=GOLD)
        else:
            self.card_values["cloud"].configure(text="EXPERIMENTAL", fg=GOLD)
        if self.selected_file:
            self.card_values["editor"].configure(text="FILE OPEN", fg=GREEN)
            self.card_subs["editor"].configure(text=Path(self.selected_file).name)
        else:
            self.card_values["editor"].configure(text="READY", fg=GREEN)
            self.card_subs["editor"].configure(text="NMS, Schedule I + NMSE")
        nmse_path = self.settings.get("nmse_executable", "")
        if nmse_path and Path(nmse_path).is_file():
            self.card_values["nmse"].configure(text="CONFIGURED", fg=GREEN)
            self.card_subs["nmse"].configure(text=Path(nmse_path).name)
        else:
            self.card_values["nmse"].configure(text="NOT SET", fg=MUTED)
            self.card_subs["nmse"].configure(text="Locate the NMSE executable")
        if self.settlement_report:
            count = len(self.settlement_report.get("settlements", []))
            issues = len(self.settlement_report.get("diagnostics", []))
            self.card_values["settlement"].configure(text=f"{count} RECORD(S)", fg=GREEN)
            self.card_subs["settlement"].configure(text=f"{issues} diagnostic(s) \u2022 preview-only until repair")
        else:
            self.card_values["settlement"].configure(text="NO SCAN", fg=MUTED)
            self.card_subs["settlement"].configure(text="Owner diagnostics")

    # ------------------------------------------------------------------ #
    # Save Library
    # ------------------------------------------------------------------ #
    def _build_saves(self, page):
        self._page_header(page, "SAVE LIBRARY",
                          "Find local Windows Xbox save packages, create SHA-256 verified backups, verify them, and restore safely.")
        top = tk.Frame(page, bg=BG)
        top.pack(fill="x", pady=(0, 8))
        tk.Label(top, text="Search:", bg=BG, fg=MUTED, font=_font(10)).pack(side="left", padx=(0, 6))
        self.save_search = tk.StringVar()
        entry = self._entry(top, textvariable=self.save_search, width=30)
        entry.pack(side="left")
        self.save_search.trace_add("write", lambda *_: self._apply_save_filter())
        self._button(top, "RESCAN", self.refresh_saves, tone="success", padx=12).pack(side="left", padx=8)
        self._button(top, "OPEN SAVE LOCATION", self.open_selected, padx=12).pack(side="left", padx=4)
        self._button(top, "SET BACKUP FOLDER", self.choose_backup, tone="ghost", padx=12).pack(side="right")
        self._button(top, "CREATE VERIFIED BACKUP", self.backup_selected, primary=True, padx=12).pack(side="right", padx=8)

        tk.Label(page, text="DETECTED LOCAL XBOX SAVE PACKAGES", bg=BG, fg=FAINT, font=_font(8, True)).pack(anchor="w", pady=(4, 4))
        tree_frame = tk.Frame(page, bg=BG)
        tree_frame.pack(fill="both", expand=True)
        cols = ("game", "package", "files", "size", "modified")
        self.tree = ttk.Treeview(tree_frame, columns=cols, show="headings", selectmode="browse", height=8)
        for col, title, width, anchor in (
            ("game", "Game / package", 190, "w"), ("package", "Package identity", 430, "w"),
            ("files", "Files", 70, "e"), ("size", "Size", 100, "e"), ("modified", "Last modified", 180, "w"),
        ):
            self.tree.heading(col, text=title)
            self.tree.column(col, width=width, anchor=anchor, stretch=(col in ("package", "modified")))
        sb = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.bind("<Double-1>", lambda _e: self.open_selected())

        bk_head = tk.Frame(page, bg=BG)
        bk_head.pack(fill="x", pady=(14, 4))
        tk.Label(bk_head, text="VERIFIED BACKUP LIBRARY", bg=BG, fg=FG, font=_font(12, True)).pack(side="left")
        self.backup_folder_label = tk.StringVar(value=str(Path(self.settings["backup_dir"])))
        tk.Label(bk_head, textvariable=self.backup_folder_label, bg=BG, fg=FAINT, font=_font(8)).pack(side="left", padx=10)
        self._button(bk_head, "OPEN BACKUP LOCATION", self.open_backup_folder, tone="ghost", padx=10, pady=5, font_size=8).pack(side="right", padx=(6, 0))
        self._button(bk_head, "EXPORT ZIP", self.export_selected_backup, tone="ghost", padx=10, pady=5, font_size=8).pack(side="right", padx=6)
        self._button(bk_head, "RESTORE SELECTED", self.restore_selected_backup, primary=True, padx=10, pady=5, font_size=8).pack(side="right", padx=6)
        self._button(bk_head, "VERIFY SELECTED", self.verify_selected_backup, tone="success", padx=10, pady=5, font_size=8).pack(side="right", padx=6)

        btree_frame = tk.Frame(page, bg=BG)
        btree_frame.pack(fill="both", expand=True)
        bcols = ("name", "created", "files", "size", "status")
        self.backup_tree = ttk.Treeview(btree_frame, columns=bcols, show="headings", selectmode="browse", height=7)
        for col, title, width, anchor in (
            ("name", "Backup folder", 300, "w"), ("created", "Created", 180, "w"),
            ("files", "Files", 60, "e"), ("size", "Size", 90, "e"), ("status", "Verification", 380, "w"),
        ):
            self.backup_tree.heading(col, text=title)
            self.backup_tree.column(col, width=width, anchor=anchor, stretch=(col == "status"))
        self.backup_tree.tag_configure("bad", foreground="#ff7d86")
        self.backup_tree.tag_configure("good", foreground=GREEN)
        bsb = ttk.Scrollbar(btree_frame, orient="vertical", command=self.backup_tree.yview)
        self.backup_tree.configure(yscrollcommand=bsb.set)
        self.backup_tree.pack(side="left", fill="both", expand=True)
        bsb.pack(side="right", fill="y")
        self.backup_tree.bind("<Double-1>", lambda _e: self.verify_selected_backup())

    def refresh(self):
        """Backward-compatible name for :meth:`refresh_saves`."""
        self.refresh_saves()

    def refresh_saves(self):
        def work():
            return scan_local_saves(), list_backups(Path(self.settings["backup_dir"]))

        def done(result, error):
            if error:
                self.log(f"Save scan failed: {error}", "error")
                return
            entries, backups = result
            self.all_entries = entries
            self.backups = backups
            self._apply_save_filter()
            self._fill_backup_tree()
            self.backup_folder_label.set(str(Path(self.settings["backup_dir"])))
            valid = sum(1 for b in backups if b.get("valid"))
            self.log(f"Scan complete: {len(entries)} local save package(s); {valid}/{len(backups)} backup(s) verified.", "ok")
            self._refresh_dashboard()

        self._run_task(work, done, "Scanning local saves and backups\u2026")

    def _apply_save_filter(self):
        needle = self.save_search.get().strip().casefold() if hasattr(self, "save_search") else ""
        if needle:
            self.entries = [e for e in self.all_entries
                            if needle in e["package"].casefold() or needle in e["display"].casefold()]
        else:
            self.entries = list(self.all_entries)
        if not hasattr(self, "tree"):
            return
        self.tree.delete(*self.tree.get_children())
        for i, e in enumerate(self.entries):
            self.tree.insert("", "end", iid=str(i), values=(
                e["display"], e["package"], e.get("files", 0), human_size(e["size"]),
                e["modified"].strftime("%Y-%m-%d %H:%M:%S"),
            ))

    def _fill_backup_tree(self):
        self.backup_tree.delete(*self.backup_tree.get_children())
        for i, b in enumerate(self.backups):
            created = b.get("created", "")
            try:
                created = datetime.datetime.fromisoformat(created).strftime("%Y-%m-%d %H:%M:%S")
            except (ValueError, TypeError):
                pass
            status = "VERIFIED \u2022 SHA-256 OK" if b["valid"] else "INVALID: " + (b.get("error") or "unknown")
            self.backup_tree.insert("", "end", iid=str(i), tags=("good" if b["valid"] else "bad",), values=(
                b["name"], created or "\u2014", b["files"], human_size(b["size"]), status,
            ))

    def selected(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Select a save", "Select a detected save package first.", parent=self)
            return None
        return self.entries[int(sel[0])]

    def _selected_backup(self):
        sel = self.backup_tree.selection()
        if not sel:
            messagebox.showinfo("Select a backup", "Select a backup in the library first.", parent=self)
            return None
        return self.backups[int(sel[0])]

    def open_selected(self):
        e = self.selected()
        if e:
            self._open_path(Path(e["wgs"]))

    def backup_selected(self):
        e = self.selected()
        if not e:
            return
        dest = Path(self.settings["backup_dir"])
        self.log(f"Creating verified backup of {e['package']}\u2026")
        self._run_task(lambda: backup_store(e["wgs"], dest), lambda result, error: self._backup_done(result, error),
                       "Creating and verifying backup\u2026")

    def _backup_done(self, folder, error):
        if error:
            self.log(f"Backup failed: {error}", "error")
            messagebox.showerror("Backup failed", redact(error), parent=self)
            return
        count = verify_backup(folder)
        self.log(f"Verified backup created: {folder} ({count} files, SHA-256 OK)", "ok")
        self.refresh_saves()

    def verify_selected_backup(self):
        b = self._selected_backup()
        if not b:
            return
        try:
            count = verify_backup(Path(b["folder"]))
        except BackupError as exc:
            self.log(f"Backup verification failed for {b['name']}: {exc}", "error")
            messagebox.showerror("Backup verification failed",
                                 f"{b['folder']}\n\n{exc}\n\nThis backup is corrupted or incomplete. Do not restore it.", parent=self)
        else:
            self.log(f"Backup verified: {b['name']} ({count} files, SHA-256 OK)", "ok")
            messagebox.showinfo("Backup verified", f"SHA-256 verification passed for {count} file(s).\n\n{b['folder']}", parent=self)

    def restore_selected_backup(self):
        b = self._selected_backup()
        if not b:
            return
        if not b["valid"]:
            messagebox.showerror("Backup is not valid",
                                 "This backup failed verification and cannot be restored.\n\n" + b.get("error", ""), parent=self)
            return
        target = b.get("source") or ""
        destination_text = target or "the original save folder is not recorded; you will choose one"
        if not messagebox.askyesno(
            "Restore backup",
            "Restore this backup?\n\n"
            f"Backup: {b['folder']}\nFiles: {b['files']} \u2022 SHA-256 verified\n\n"
            f"Destination: {destination_text}\n\n"
            "Close the game first. XCSE verifies the backup, makes a safety backup of the current save, "
            "then swaps the files in. Continue?",
            parent=self, icon="warning",
        ):
            return
        backup_root = Path(self.settings["backup_dir"])
        self._run_task(lambda: restore_backup(Path(b["folder"]), backup_root=backup_root,
                                              log=lambda m: self.after(0, lambda: self.log(str(m)))),
                       self._restore_done, "Restoring backup\u2026")

    def _restore_done(self, result, error):
        if error:
            text = describe_error(error)
            self.log(f"Restore failed: {error}", "error")
            messagebox.showerror("Restore failed", f"{text['message']}\n\n{redact(error)}\n\nNo backup was deleted.", parent=self)
            return
        self.log(f"Restored {result['files']} file(s) to {result['restored_to']}. Safety backup: {result['safety_backup'] or 'none'}", "ok")
        messagebox.showinfo("Restore complete",
                            f"Restored {result['files']} file(s) to:\n{result['restored_to']}\n\n"
                            f"Safety backup of the previous save:\n{result['safety_backup'] or '(destination was empty)'}\n\n"
                            "Start the game and check the save before uploading anything.", parent=self)
        self.refresh_saves()

    def export_selected_backup(self):
        b = self._selected_backup()
        if not b:
            return
        if not b["valid"]:
            messagebox.showerror("Backup is not valid", "Only a verified backup can be exported.", parent=self)
            return
        path = filedialog.asksaveasfilename(parent=self, title="Export backup as ZIP", defaultextension=".zip",
                                            initialfile=f"{b['name']}.zip", filetypes=[("ZIP archive", "*.zip")])
        if not path:
            return
        try:
            export_store_zip(Path(b["folder"]), Path(path))
        except Exception as exc:
            messagebox.showerror("Export failed", redact(exc), parent=self)
            return
        self.log(f"Backup exported: {path}", "ok")
        messagebox.showinfo("Backup exported", path, parent=self)

    def choose_backup(self):
        d = filedialog.askdirectory(parent=self, title="Choose backup folder", initialdir=self.settings["backup_dir"])
        if d:
            self.settings["backup_dir"] = d
            save_settings(self.settings)
            self.log(f"Backup destination: {d}", "ok")
            self.refresh_saves()

    def open_backup_folder(self):
        p = Path(self.settings["backup_dir"])
        p.mkdir(parents=True, exist_ok=True)
        self._open_path(p)

    # ------------------------------------------------------------------ #
    # Built-in Save Editor (graphical + raw JSON)
    # ------------------------------------------------------------------ #
    def _build_editor(self, page):
        self._page_header(page, "SAVE EDITOR",
                          "Full graphical No Man's Sky and Schedule I save editor with raw JSON fallback and an optional NMSE "
                          "editor view. Opens Xbox cloud data files, .hg saves and JSON. A backup is made before every write.")
        bar = tk.Frame(page, bg=BG)
        bar.pack(fill="x", pady=(0, 6))
        compact_btn = {"padx": 8, "pady": 7, "font_size": 8}
        self._button(bar, "OPEN SAVE", self.open_save, primary=True, **compact_btn).pack(side="left", padx=(0, 4))
        self._button(bar, "SAVE", self.save_json_file, tone="success", **compact_btn).pack(side="left", padx=3)
        self._button(bar, "SAVE AS\u2026", lambda: self.save_json_file(as_new=True), **compact_btn).pack(side="left", padx=3)
        self._button(bar, "RELOAD", self.reload_editor, **compact_btn).pack(side="left", padx=3)
        self._button(bar, "VALIDATE", self.validate_editor, **compact_btn).pack(side="left", padx=3)
        self._button(bar, "UNDO", lambda: self._undo_redo("edit_undo"), **compact_btn).pack(side="left", padx=3)
        self._button(bar, "REDO", lambda: self._undo_redo("edit_redo"), **compact_btn).pack(side="left", padx=3)
        self._button(bar, "COMPARE\u2026", self.compare_editor_with_file, **compact_btn).pack(side="left", padx=3)
        self._button(bar, "RAW JSON", lambda: self._set_editor_mode("raw"), tone="ghost", **compact_btn).pack(side="right", padx=(3, 0))
        self._button(bar, "NMSE", lambda: self._set_editor_mode("nmse"), tone="ghost", **compact_btn).pack(side="right", padx=3)
        self._button(bar, "GRAPHICAL", lambda: self._set_editor_mode("graphical"), tone="gold", **compact_btn).pack(side="right", padx=3)

        self.raw_tools = tk.Frame(page, bg=BG)
        self._button(self.raw_tools, "FORMAT", self.format_editor, padx=10, pady=5, font_size=8).pack(side="left", padx=(0, 4))
        self._button(self.raw_tools, "COMPACT", self.compact_editor, padx=10, pady=5, font_size=8).pack(side="left", padx=4)
        self.tree_var = tk.BooleanVar(value=True)
        tk.Checkbutton(self.raw_tools, text="Tree view", variable=self.tree_var, command=self._toggle_tree,
                       bg=BG, fg=FG, selectcolor=PANEL, activebackground=BG, activeforeground=FG,
                       font=_font(9), highlightthickness=0).pack(side="left", padx=10)
        tk.Label(self.raw_tools, text="Raw JSON editing changes the save file directly. Unknown fields are preserved.",
                 bg=BG, fg=FAINT, font=_font(8)).pack(side="left", padx=8)

        self.find_bar = tk.Frame(page, bg=PANEL, highlightthickness=1, highlightbackground=LINE)
        tk.Label(self.find_bar, text="Find:", bg=PANEL, fg=MUTED, font=_font(9)).pack(side="left", padx=(10, 4), pady=6)
        self.find_var = tk.StringVar()
        self.replace_var = tk.StringVar()
        self.regex_var = tk.BooleanVar(value=False)
        self.case_var = tk.BooleanVar(value=False)
        self.find_entry = self._entry(self.find_bar, textvariable=self.find_var, width=24)
        self.find_entry.pack(side="left", padx=4, pady=6)
        tk.Label(self.find_bar, text="Replace:", bg=PANEL, fg=MUTED, font=_font(9)).pack(side="left", padx=(10, 4))
        self._entry(self.find_bar, textvariable=self.replace_var, width=24).pack(side="left", padx=4, pady=6)
        tk.Checkbutton(self.find_bar, text="Regex", variable=self.regex_var, bg=PANEL, fg=FG, selectcolor=PANEL2,
                       activebackground=PANEL, activeforeground=FG, font=_font(9), highlightthickness=0).pack(side="left", padx=6)
        tk.Checkbutton(self.find_bar, text="Match case", variable=self.case_var, bg=PANEL, fg=FG, selectcolor=PANEL2,
                       activebackground=PANEL, activeforeground=FG, font=_font(9), highlightthickness=0).pack(side="left", padx=6)
        self._button(self.find_bar, "FIND NEXT", self.find_next, tone="success", padx=10, pady=5, font_size=8).pack(side="left", padx=4)
        self._button(self.find_bar, "REPLACE ALL", self.replace_all_editor, padx=10, pady=5, font_size=8).pack(side="left", padx=4)

        info = tk.Frame(page, bg=BG)
        info.pack(fill="x", pady=(0, 6))
        self.file_label = tk.StringVar(value="No file loaded")
        self.editor_state = tk.StringVar(value="Open a save file or JSON file to begin.")
        tk.Label(info, textvariable=self.file_label, bg=BG, fg=GOLD, font=_font(9, True), anchor="w").pack(side="left")
        self.editor_state_label = tk.Label(info, textvariable=self.editor_state, bg=BG, fg=MUTED, font=_font(9), anchor="e")
        self.editor_state_label.pack(side="right")

        self.editor_body = tk.Frame(page, bg=BG)
        self.editor_body.pack(fill="both", expand=True)
        self.editor_body.grid_rowconfigure(0, weight=1)
        self.editor_body.grid_columnconfigure(0, weight=1)

        # ---------- Raw JSON panel ----------
        self.raw_panel = tk.Frame(self.editor_body, bg=BG)
        self.raw_panel.grid(row=0, column=0, sticky="nsew")
        self.raw_panel.grid_rowconfigure(0, weight=1)
        self.raw_panel.grid_columnconfigure(0, weight=1, minsize=250)
        self.raw_panel.grid_columnconfigure(1, weight=3, minsize=420)
        self.editor_tree_frame = tk.Frame(self.raw_panel, bg=BG)
        self.editor_tree_frame.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        self.editor_tree_frame.grid_rowconfigure(1, weight=1)
        self.editor_tree_frame.grid_columnconfigure(0, weight=1)
        tk.Label(self.editor_tree_frame, text="JSON TREE", bg=BG, fg=FAINT, font=_font(8, True)).grid(row=0, column=0, sticky="w", pady=(0, 4))
        ttree = tk.Frame(self.editor_tree_frame, bg=BG)
        ttree.grid(row=1, column=0, sticky="nsew")
        self.json_tree = ttk.Treeview(ttree, columns=("value", "type"), show="tree headings", selectmode="browse")
        self.json_tree.heading("#0", text="Key / index")
        self.json_tree.heading("value", text="Value")
        self.json_tree.heading("type", text="Type")
        self.json_tree.column("#0", width=200, minwidth=120, stretch=True)
        self.json_tree.column("value", width=170, minwidth=80, stretch=True)
        self.json_tree.column("type", width=64, minwidth=50, stretch=False, anchor="center")
        tsb = ttk.Scrollbar(ttree, orient="vertical", command=self.json_tree.yview)
        self.json_tree.configure(yscrollcommand=tsb.set)
        self.json_tree.pack(side="left", fill="both", expand=True)
        tsb.pack(side="right", fill="y")
        self.json_tree.bind("<<TreeviewOpen>>", self._expand_tree_node)

        self.editor_text_frame = tk.Frame(self.raw_panel, bg=BG)
        self.editor_text_frame.grid(row=0, column=1, sticky="nsew")
        self.editor_text_frame.grid_rowconfigure(0, weight=1)
        self.editor_text_frame.grid_columnconfigure(0, weight=1)
        self.json_text = tk.Text(self.editor_text_frame, bg="#0a0f0c", fg="#e2f0e6", insertbackground=GREEN,
                                 selectbackground="#245137", selectforeground=WHITE, font=_mono(10), wrap="none",
                                 undo=True, maxundo=-1, autoseparators=True, relief="flat", highlightthickness=1,
                                 highlightbackground=LINE, highlightcolor=GREEN, padx=8, pady=6)
        ysb = ttk.Scrollbar(self.editor_text_frame, orient="vertical", command=self.json_text.yview)
        xsb = ttk.Scrollbar(self.editor_text_frame, orient="horizontal", command=self.json_text.xview)
        self.json_text.configure(yscrollcommand=ysb.set, xscrollcommand=xsb.set)
        self.json_text.grid(row=0, column=0, sticky="nsew")
        ysb.grid(row=0, column=1, sticky="ns")
        xsb.grid(row=1, column=0, sticky="ew")
        self.json_text.tag_configure("changed", background="#3a2f12", foreground="#ffe08a")
        self.json_text.tag_configure("find", background="#1f4a31", foreground="#d9ffe6")
        self.json_text.tag_configure("find_current", background=GOLD, foreground="#111111")
        self.json_text.tag_configure("error", background="#5a1a20", foreground="#ffd7da")
        self.json_text.bind("<KeyRelease>", lambda _e: self._schedule_editor_update())
        self.json_text.bind("<<Paste>>", lambda _e: self._schedule_editor_update(40))
        self.json_text.bind("<<Cut>>", lambda _e: self._schedule_editor_update(40))
        self.json_text.bind("<<Undo>>", lambda _e: self._schedule_editor_update(40))
        self.json_text.bind("<<Redo>>", lambda _e: self._schedule_editor_update(40))
        self.json_text.bind("<Control-s>", lambda _e: (self.save_json_file(), "break")[1])
        self.json_text.bind("<Control-f>", lambda _e: (self.find_entry_focus(), "break")[1])

        # ---------- Graphical save editor panel ----------
        self.graphical_panel = tk.Frame(self.editor_body, bg=BG)
        self.graphical_panel.grid(row=0, column=0, sticky="nsew")
        self.graphical_panel.grid_rowconfigure(0, weight=1)
        self.graphical_panel.grid_columnconfigure(0, weight=0, minsize=230)
        self.graphical_panel.grid_columnconfigure(1, weight=1)
        left = tk.Frame(self.graphical_panel, bg=BG, width=230)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        left.grid_propagate(False)
        tk.Label(left, text="SAVE SECTIONS", bg=BG, fg=FAINT, font=_font(8, True)).pack(anchor="w", pady=(0, 4))
        self.section_list = tk.Listbox(left, bg=PANEL, fg=FG, selectbackground=GREEN_DARK, selectforeground=WHITE,
                                       font=_font(10), relief="flat", highlightthickness=1,
                                       highlightbackground=LINE, activestyle="none")
        self.section_list.pack(fill="both", expand=True)
        self.section_list.bind("<<ListboxSelect>>", self._on_section_select)

        right = tk.Frame(self.graphical_panel, bg=BG)
        right.grid(row=0, column=1, sticky="nsew")
        right.grid_rowconfigure(1, weight=1)
        right.grid_columnconfigure(0, weight=1)
        self.graph_title = tk.StringVar(value="Open a save file to start.")
        self.graph_subtitle = tk.StringVar(value="The graphical editor works on decoded No Man's Sky save data directly.")
        tk.Label(right, textvariable=self.graph_title, bg=BG, fg=FG, font=_font(13, True), anchor="w").pack(fill="x")
        tk.Label(right, textvariable=self.graph_subtitle, bg=BG, fg=MUTED, font=_font(9), anchor="w",
                 justify="left", wraplength=900).pack(fill="x", pady=(0, 6))
        self.graph_right = tk.Frame(right, bg=BG)
        self.graph_right.pack(fill="both", expand=True)
        self.graph_right.grid_rowconfigure(0, weight=1)
        self.graph_right.grid_columnconfigure(0, weight=1)

        self.graph_scroll_outer = tk.Frame(self.graph_right, bg=BG)
        self.graph_scroll_outer.grid(row=0, column=0, sticky="nsew")
        top_row = tk.Frame(self.graph_scroll_outer, bg=BG)
        top_row.pack(fill="both", expand=True)
        self._graph_canvas = tk.Canvas(top_row, bg=BG, highlightthickness=0)
        gsb = ttk.Scrollbar(top_row, orient="vertical", command=self._graph_canvas.yview)
        self.graph_form = tk.Frame(self._graph_canvas, bg=PANEL, highlightthickness=1, highlightbackground=LINE)
        self._graph_window = self._graph_canvas.create_window((0, 0), window=self.graph_form, anchor="nw")
        self._graph_canvas.configure(yscrollcommand=gsb.set)
        self._graph_canvas.pack(side="left", fill="both", expand=True)
        gsb.pack(side="right", fill="y")
        self.graph_form.bind("<Configure>", self._on_graph_form_configure)
        self._graph_canvas.bind("<Configure>", self._on_graph_canvas_configure)
        bottom = tk.Frame(self.graph_scroll_outer, bg=BG)
        bottom.pack(fill="x", pady=(6, 0))
        self.graph_status = tk.StringVar(value="")
        tk.Label(bottom, textvariable=self.graph_status, bg=BG, fg=MUTED, font=_font(9), anchor="w").pack(side="left")
        self._button(bottom, "APPLY CHANGES", self._apply_graphical_form, tone="success", padx=12, pady=6,
                     font_size=9).pack(side="right")

        self.node_panel = tk.Frame(self.graph_right, bg=BG)
        self.node_panel.grid(row=0, column=0, sticky="nsew")
        search_row = tk.Frame(self.node_panel, bg=BG)
        search_row.pack(fill="x", pady=(0, 4))
        tk.Label(search_row, text="SEARCH ALL VALUES:", bg=BG, fg=FAINT, font=_font(8, True)).pack(side="left", padx=(0, 6))
        self.node_search_var = tk.StringVar()
        self.node_search_entry = self._entry(search_row, textvariable=self.node_search_var, width=36)
        self.node_search_entry.pack(side="left")
        ntree_frame = tk.Frame(self.node_panel, bg=BG)
        ntree_frame.pack(fill="both", expand=True)
        self.node_tree = ttk.Treeview(ntree_frame, columns=("value", "type"), show="tree headings",
                                      selectmode="browse", height=12)
        self.node_tree.heading("#0", text="Field (readable name [game key])")
        self.node_tree.heading("value", text="Value")
        self.node_tree.heading("type", text="Type")
        self.node_tree.column("#0", width=330, minwidth=150, stretch=True)
        self.node_tree.column("value", width=300, minwidth=100, stretch=True)
        self.node_tree.column("type", width=70, minwidth=55, stretch=False, anchor="center")
        nsb = ttk.Scrollbar(ntree_frame, orient="vertical", command=self.node_tree.yview)
        self.node_tree.configure(yscrollcommand=nsb.set)
        self.node_tree.pack(side="left", fill="both", expand=True)
        nsb.pack(side="right", fill="y")
        self.node_tree.bind("<<TreeviewSelect>>", self._on_node_select)

        self.node_info = tk.StringVar(value="Select a field in the tree.")
        tk.Label(self.node_panel, textvariable=self.node_info, bg=BG, fg=GOLD, font=_mono(9), anchor="w").pack(fill="x", pady=(4, 2))
        node_edit = tk.Frame(self.node_panel, bg=PANEL, highlightthickness=1, highlightbackground=LINE)
        node_edit.pack(fill="x", pady=(0, 4))
        node_edit.grid_columnconfigure(1, weight=1)
        tk.Label(node_edit, text="Key:", bg=PANEL, fg=MUTED, font=_font(9)).grid(row=0, column=0, sticky="w", padx=(10, 6), pady=(8, 2))
        self.node_key_var = tk.StringVar()
        self._entry(node_edit, textvariable=self.node_key_var, width=28).grid(row=0, column=1, sticky="w", padx=4, pady=(8, 2))
        tk.Label(node_edit, text="Value:", bg=PANEL, fg=MUTED, font=_font(9)).grid(row=1, column=0, sticky="nw", padx=(10, 6), pady=2)
        self.node_value_text = tk.Text(node_edit, height=3, bg="#0a0f0c", fg="#e2f0e6", insertbackground=GREEN,
                                       selectbackground="#245137", selectforeground=WHITE, font=_mono(9), wrap="word",
                                       relief="flat", highlightthickness=1, highlightbackground=LINE,
                                       highlightcolor=GREEN, padx=6, pady=4)
        self.node_value_text.grid(row=1, column=1, sticky="ew", padx=4, pady=2)
        nbtns = tk.Frame(node_edit, bg=PANEL)
        nbtns.grid(row=2, column=0, columnspan=2, sticky="w", padx=8, pady=(4, 8))
        nb = {"padx": 9, "pady": 5, "font_size": 8}
        self._button(nbtns, "APPLY VALUE", self._apply_node_value, tone="success", **nb).pack(side="left", padx=2)
        self._button(nbtns, "RENAME KEY", self._rename_node, **nb).pack(side="left", padx=2)
        self._button(nbtns, "ADD CHILD", self._add_node_child, **nb).pack(side="left", padx=2)
        self._button(nbtns, "DELETE", self._delete_node, tone="danger", **nb).pack(side="left", padx=2)
        self._button(nbtns, "OPEN IN RAW JSON", self._open_node_in_raw, tone="ghost", **nb).pack(side="left", padx=2)
        self.node_search_var.trace_add("write", self._on_node_search_change)

        # ---------- NMSE editor panel (external editor hand-off) ----------
        self.nmse_panel = tk.Frame(self.editor_body, bg=BG)
        self.nmse_panel.grid(row=0, column=0, sticky="nsew")
        head = tk.Frame(self.nmse_panel, bg=BG)
        head.pack(fill="x", pady=(0, 6))
        tk.Label(head, text="NMSE EDITOR (EXTERNAL)", bg=BG, fg=GREEN, font=_font(13, True), anchor="w").pack(anchor="w")
        tk.Label(head, text=("Hand a downloaded No Man's Sky save to NMSE, an external editor. XCSE exports the "
                             "download, opens the export folder, compares edits and imports them with a verified backup."),
                 bg=BG, fg=MUTED, font=_font(9), anchor="w", justify="left", wraplength=980).pack(anchor="w", pady=(2, 0))

        exe_row = tk.Frame(self.nmse_panel, bg=BG)
        exe_row.pack(fill="x", pady=(0, 3))
        self._button(exe_row, "DETECT NMSE", self.detect_nmse_action, tone="success", **compact_btn).pack(side="left", padx=(0, 4))
        self._button(exe_row, "LOCATE NMSE EXECUTABLE\u2026", self.locate_nmse, primary=True, **compact_btn).pack(side="left", padx=3)
        self._button(exe_row, "LAUNCH NMSE", self.launch_nmse, **compact_btn).pack(side="left", padx=3)
        self._button(exe_row, "GET NMSE", lambda: self._open_path("https://github.com/vectorcmdr/NMSE/releases/latest"),
                     **compact_btn).pack(side="left", padx=3)
        self.nmse_path = tk.StringVar(value=self.settings.get("nmse_executable", "") or "NMSE not configured")
        tk.Label(self.nmse_panel, textvariable=self.nmse_path, bg=BG, fg=MUTED, font=_mono(9), anchor="w",
                 wraplength=1000).pack(fill="x", pady=(0, 6))

        down_row = tk.Frame(self.nmse_panel, bg=BG)
        down_row.pack(fill="x", pady=(0, 4))
        tk.Label(down_row, text="DOWNLOAD:", bg=BG, fg=FAINT, font=_font(8, True)).pack(side="left", padx=(0, 6))
        self.nmse_download_var = tk.StringVar(value="No download selected")
        tk.Label(down_row, textvariable=self.nmse_download_var, bg=BG, fg=GOLD, font=_mono(9), anchor="w").pack(
            side="left", fill="x", expand=True)
        self._button(down_row, "CHOOSE DOWNLOAD\u2026", self.choose_nmse_folder, **compact_btn).pack(side="right", padx=(3, 0))
        self._button(down_row, "OPEN DOWNLOADS", self.open_downloads_folder, tone="ghost", **compact_btn).pack(side="right", padx=3)

        flow = tk.Frame(self.nmse_panel, bg=BG)
        flow.pack(fill="x", pady=(4, 6))
        self._button(flow, "1. EXPORT TO NMSE", lambda: self.nmse_action("export"), primary=True, **compact_btn).pack(side="left", padx=(0, 4))
        self._button(flow, "2. COMPARE ORIGINAL VS MODIFIED", lambda: self.nmse_action("compare"), **compact_btn).pack(side="left", padx=3)
        self._button(flow, "3. IMPORT EDITED SAVES", lambda: self.nmse_action("import"), tone="success", **compact_btn).pack(side="left", padx=3)
        self._button(flow, "OPEN NMSE FOLDER", self.open_nmse_export_folder, tone="gold", **compact_btn).pack(side="right")
        frame, self.nmse_editor_text = self._scrolled_text(self.nmse_panel, height=14, mono=True, wrap="word")
        frame.pack(fill="both", expand=True)
        self.nmse_editor_text.configure(state="normal")
        self.nmse_editor_text.insert("end", self._nmse_intro_text())
        self.nmse_editor_text.configure(state="disabled")

        self._node_ready = True
        self._set_editor_mode("graphical")

    def _on_graph_form_configure(self, _event=None):
        try:
            self._graph_canvas.configure(scrollregion=self._graph_canvas.bbox("all"))
        except tk.TclError:
            pass

    def _on_graph_canvas_configure(self, event):
        try:
            self._graph_canvas.itemconfigure(self._graph_window, width=event.width)
        except tk.TclError:
            pass

    def _file_label_text(self, path: Path | None = None) -> str:
        path = path or self.selected_file
        if not path:
            return "Untitled (not saved)"
        label = (self._save_meta or {}).get("label", "")
        return f"{path}  \u2022  {label}" if label else str(path)

    def _editor_root(self):
        return save_edit.parse_document(self._editor_text())

    def _clear_graph_form(self):
        self._graph_fields = []
        for child in self.graph_form.winfo_children():
            child.destroy()

    def _add_graph_note(self, text: str, color: str = MUTED):
        tk.Label(self.graph_form, text=text, bg=PANEL, fg=color, font=_font(9), justify="left",
                 wraplength=820, anchor="w").pack(fill="x", padx=14, pady=(10, 4))

    def _add_graph_group(self, text: str):
        tk.Label(self.graph_form, text=text, bg=PANEL, fg=GREEN, font=_font(9, True), anchor="w").pack(
            fill="x", padx=14, pady=(10, 2))

    def _add_graph_fields(self, specs: list[dict]):
        if not specs:
            self._add_graph_note("No editable scalar values were found in this section.")
            return
        for spec in specs:
            row = tk.Frame(self.graph_form, bg=PANEL)
            row.pack(fill="x", padx=12, pady=3)
            row.grid_columnconfigure(1, weight=1)
            tk.Label(row, text=spec["label"], bg=PANEL, fg=MUTED, font=_font(9), anchor="w").grid(
                row=0, column=0, sticky="w", padx=(4, 10))
            if spec["kind"] == "bool":
                var = tk.BooleanVar(value=bool(spec["value"]))
                tk.Checkbutton(row, text="true / false", variable=var, bg=PANEL, fg=FG, selectcolor=PANEL2,
                               activebackground=PANEL, activeforeground=FG, font=_font(9),
                               highlightthickness=0).grid(row=0, column=1, sticky="w")
            else:
                var = tk.StringVar(value=spec["display"])
                self._entry(row, textvariable=var, width=48).grid(row=0, column=1, sticky="w")
            self._graph_fields.append({"spec": spec, "var": var, "kind": spec["kind"]})
        tk.Frame(self.graph_form, bg=PANEL, height=8).pack()

    def _add_form_combo(self, label: str, values: list[str], current: int, command) -> ttk.Combobox:
        row = tk.Frame(self.graph_form, bg=PANEL)
        row.pack(fill="x", padx=12, pady=(10, 2))
        tk.Label(row, text=label, bg=PANEL, fg=GOLD, font=_font(9, True)).pack(side="left", padx=(4, 8))
        box = ttk.Combobox(row, state="readonly", width=52, font=_font(9))
        box["values"] = values
        if values:
            box.current(max(0, min(current, len(values) - 1)))
        box.pack(side="left", fill="x", expand=True)
        box.bind("<<ComboboxSelected>>", command)
        return box

    def _nmse_intro_text(self):
        return (
            "NMSE EDITOR WORKFLOW (EXTERNAL EDITOR)\n"
            "1. Download a verified Xbox cloud backup in Xbox Cloud Sync.\n"
            "2. Choose the download folder, then click 1. EXPORT TO NMSE. XCSE copies every editable save file "
            "to <download>\\nmse and opens that folder.\n"
            "3. In NMSE, open the nmse folder, edit the save and save it there.\n"
            "4. Click 2. COMPARE ORIGINAL VS MODIFIED to review changed files. Missing files or invalid JSON stop the import.\n"
            "5. Click 3. IMPORT EDITED SAVES. XCSE makes a timestamped backup in <download>\\nmse-backups, writes the "
            "changed files atomically and verifies them.\n"
            "6. Use Xbox Cloud Sync -> 3. UPLOAD and pick the same download. Test the save in game first.\n\n"
            "NMSE is a separate project (AGPL-3.0). XCSE can detect, configure and launch an installed copy and "
            "exchange files with it. XCSE does not bundle or redistribute NMSE.\n"
        )

    def _refresh_nmse_panel(self):
        if not hasattr(self, "nmse_path"):
            return
        path = self.settings.get("nmse_executable", "")
        self.nmse_path.set(path or "NMSE not configured")
        folder = self._nmse_download_folder
        if folder and Path(folder).is_dir():
            suffix = "  (exported: nmse folder ready)" if (Path(folder) / "nmse").is_dir() else ""
            self.nmse_download_var.set(f"{folder}{suffix}")
        else:
            self.nmse_download_var.set("No download selected")

    def _set_editor_mode(self, mode: str):
        mode = mode if mode in ("graphical", "raw", "nmse") else "graphical"
        previous = self._editor_mode
        self._editor_mode = mode
        if mode == "graphical":
            if previous != "graphical":
                # Raw text and NMSE edits are not part of the graphical undo stack.
                self._graph_undo = []
                self._graph_redo = []
            self.graphical_panel.tkraise()
            if self.raw_tools.winfo_manager():
                self.raw_tools.pack_forget()
            if self.find_bar.winfo_manager():
                self.find_bar.pack_forget()
            self._refresh_graph_view(preserve_section=True)
        elif mode == "raw":
            if previous != "raw":
                # Start a clean raw undo history after graphical changes.
                self.json_text.edit_reset()
            self.raw_panel.tkraise()
            if not self.raw_tools.winfo_manager():
                self.raw_tools.pack(fill="x", pady=(0, 6), before=self.editor_body)
            if not self.find_bar.winfo_manager():
                self.find_bar.pack(fill="x", pady=(0, 6), before=self.editor_body)
            if self.tree_var.get():
                self._refresh_json_tree()
        else:
            self.nmse_panel.tkraise()
            if self.raw_tools.winfo_manager():
                self.raw_tools.pack_forget()
            if self.find_bar.winfo_manager():
                self.find_bar.pack_forget()
            self._refresh_nmse_panel()

    def _refresh_graph_view(self, preserve_section: bool = True):
        if not hasattr(self, "section_list"):
            return
        self._clear_graph_form()
        text = self._editor_text()
        if not text.strip():
            self._graph_sections = []
            self._graph_game = ""
            self.section_list.delete(0, "end")
            self.graph_title.set("No save loaded")
            self.graph_subtitle.set("Click OPEN SAVE or OPEN SCHEDULE I SAVE and choose a No Man's Sky save (.hg, Xbox data file), "
                                    "a Schedule I JSON save or any JSON file.")
            self._add_graph_note("The built-in graphical editor reads the save directly. No other editor is needed.")
            return
        try:
            root = save_edit.parse_document(text)
        except JsonValidationError as exc:
            self._graph_sections = []
            self._graph_game = ""
            self.section_list.delete(0, "end")
            self.graph_title.set("Fix the JSON to use the graphical editor")
            self.graph_subtitle.set(str(exc))
            self._add_graph_note("Switch to RAW JSON, fix the error, then return to GRAPHICAL.", "#ff7d86")
            return
        mapping = save_edit.default_key_map()
        try:
            from . import schedule_one
            is_schedule_one = schedule_one.detect_document(root, self.selected_file)
        except Exception:
            schedule_one, is_schedule_one = None, False
        if save_edit.detect_save_kind(root, mapping):
            self._graph_game = "nms"
            sections = save_edit.events_sections(root, mapping)
        elif is_schedule_one:
            self._graph_game = "schedule_one"
            sections = schedule_one.sections(root, self.selected_file)
        else:
            self._graph_game = ""
            sections = save_edit.events_sections(root, mapping)
        self._graph_sections = sections
        self.section_list.delete(0, "end")
        for section in sections:
            self.section_list.insert("end", section["title"])
        ids = [s["id"] for s in sections]
        if not preserve_section or self._graph_section_id not in ids:
            self._graph_section_id = "overview" if "overview" in ids else (ids[0] if ids else "")
        if self._graph_section_id in ids:
            index = ids.index(self._graph_section_id)
            self.section_list.selection_clear(0, "end")
            self.section_list.selection_set(index)
            self.section_list.see(index)
        self._show_graph_section()

    def _on_section_select(self, _event=None):
        sel = self.section_list.curselection()
        if not sel or sel[0] >= len(self._graph_sections):
            return
        self._graph_section_id = self._graph_sections[sel[0]]["id"]
        self._graph_record_index = 0
        self._graph_inventory_index = 0
        self._graph_slot_index = 0
        self._show_graph_section()

    def _show_graph_section(self):
        section = next((s for s in self._graph_sections if s["id"] == self._graph_section_id), None)
        if section is None:
            return
        self.graph_title.set(section["title"])
        self.graph_subtitle.set(section["subtitle"])
        self.graph_status.set("Edits are written only when you click APPLY CHANGES.")
        if section["id"] == "all":
            self.node_panel.tkraise()
            self._refresh_node_tree()
            return
        self.graph_scroll_outer.tkraise()
        self._clear_graph_form()
        try:
            root = self._editor_root()
        except JsonValidationError as exc:
            self._add_graph_note("The JSON is not valid: " + str(exc), "#ff7d86")
            return
        mapping = save_edit.default_key_map()
        section_id = section["id"]
        if getattr(self, "_graph_game", "") == "schedule_one":
            from . import schedule_one
            kind = schedule_one.file_kind(root, self.selected_file)
            self._add_graph_note(schedule_one.section_note(kind))
            specs = schedule_one.section_fields(section_id, root, self.selected_file)
            if specs:
                self._add_graph_fields(specs)
            else:
                self._add_graph_note("No editable scalar values were found in this section. "
                                     "Use All values or RAW JSON to edit this file.")
            return
        if section_id == "overview":
            self._add_graph_note("File and save details. Edit a value, then click APPLY CHANGES.")
            self._add_graph_fields(save_edit.overview_fields(root, mapping))
            return
        if section_id == "player":
            specs = save_edit.player_fields(root, mapping)
            if not specs:
                self._add_graph_note("No readable PlayerStateData object was found. Use All values or RAW JSON to edit this save.")
                return
            self._add_graph_note("Currencies, health, shield, energy and the other player values found in the active save.")
            self._add_graph_fields(specs)
            return
        if section_id == "inventories":
            inventories = section.get("inventories", [])
            if not inventories:
                self._add_graph_note("No inventory with readable Slots was found. Use All values or RAW JSON to edit this save.")
                return
            self._graph_inventory_index = max(0, min(self._graph_inventory_index, len(inventories) - 1))
            inv = inventories[self._graph_inventory_index]
            self._graph_inventory_box = self._add_form_combo(
                "Inventory:", [item["title"] for item in inventories], self._graph_inventory_index,
                self._on_inventory_change)
            slots = inv.get("slots", [])
            if slots:
                self._graph_slot_index = max(0, min(self._graph_slot_index, len(slots) - 1))
                labels = [save_edit.slot_label(mapping, slot, i) for i, slot in enumerate(slots)]
                self._graph_slot_box = self._add_form_combo(
                    "Slot:", labels, self._graph_slot_index, self._on_slot_change)
                self._add_graph_fields(save_edit.inventory_fields(inv, self._graph_slot_index, mapping))
            else:
                self._add_graph_note("This inventory has no item slots.")
                self._add_graph_fields(save_edit.inventory_fields(inv, -1, mapping))
            return
        record_section = section.get("records")
        if record_section is not None:
            records = record_section.get("records", [])
            if not records:
                self._add_graph_note("No records were found for this section.")
                return
            self._graph_record_index = max(0, min(self._graph_record_index, len(records) - 1))
            self._graph_record_box = self._add_form_combo(
                "Record:", [item["label"] for item in records], self._graph_record_index,
                self._on_record_change)
            if section_id == "starships" and getattr(self, "_graph_game", "") == "nms":
                self._add_ship_file_controls()
            record = records[self._graph_record_index]
            value = record["value"]
            if not isinstance(value, dict):
                self._add_graph_note("This record is not an object. Use All values or RAW JSON to edit it.")
                return
            if not value:
                self._add_graph_note("This is an empty slot. Choose another record, or use All values to edit its fields.")
                return
            self._add_graph_note("Edit the fields of the selected record. Object and array fields are available in All values.")
            specs = save_edit.flatten_scalars(value, mapping, base_pointer=record["pointer"],
                                              max_depth=2, max_fields=120)
            self._add_graph_fields(specs)
            return
        self._add_graph_note("This section is not available for this save.")

    def _add_ship_file_controls(self):
        box = tk.Frame(self.graph_form, bg=PANEL2, highlightthickness=1, highlightbackground=LINE)
        box.pack(fill="x", padx=12, pady=(4, 6))
        tk.Label(box, text="TAZMD NMS CORVETTE OPTIMIZER SHIP FILES", bg=PANEL2, fg=GOLD,
                 font=_font(8, True), anchor="w").pack(fill="x", padx=8, pady=(6, 0))
        tk.Label(box, text=("EXPORT writes the selected ship as .nmscorv, .nmsship or .so. IMPORT reads .nmscorv, "
                            ".nmsship, .so or Objects JSON into the selected slot. Imports stay in the editor "
                            "until you click SAVE."),
                 bg=PANEL2, fg=MUTED, font=_font(8), justify="left", wraplength=820, anchor="w").pack(
                     fill="x", padx=8, pady=(2, 4))
        row = tk.Frame(box, bg=PANEL2)
        row.pack(fill="x", padx=8, pady=(0, 6))
        self._button(row, "EXPORT SHIP FILE\u2026", self.export_ship_file, tone="success", padx=10, pady=5,
                     font_size=8).pack(side="left", padx=(0, 6))
        self._button(row, "IMPORT SHIP FILE\u2026", self.import_ship_file, tone="gold", padx=10, pady=5,
                     font_size=8).pack(side="left")

    def _corvette_root_slot(self, title):
        try:
            root = self._editor_root()
        except JsonValidationError as exc:
            messagebox.showerror(title, f"Fix the JSON first:\n\n{exc}", parent=self)
            return None, None, None
        if getattr(self, "_graph_game", "") != "nms":
            messagebox.showinfo(title, "Open a No Man's Sky save to use Tazmd Corvette Optimizer ship files.", parent=self)
            return None, None, None
        slots = corvette_optimizer.ship_slots(root)
        index = self._graph_record_index
        if index < 0 or index >= len(slots):
            messagebox.showinfo(title, "Select a ship slot in the Starships section first.", parent=self)
            return None, None, None
        return root, index, slots[index]

    def export_ship_file(self):
        root, index, slot = self._corvette_root_slot("Export ship")
        if root is None:
            return
        if not slot.get("has_ship"):
            messagebox.showinfo("Export ship", "This ship slot is empty. Select a ship with a ShipOwnership record.", parent=self)
            return
        default_name = corvette_optimizer.safe_file_name(slot.get("name") or "Corvette")
        initial_dir = self.settings.get("last_ship_dir") or self.settings.get("last_json_dir", self.settings["backup_dir"])
        path = filedialog.asksaveasfilename(
            parent=self, title="Export ship for Tazmd Corvette Optimizer", initialfile=default_name,
            initialdir=initial_dir, defaultextension=".nmscorv",
            filetypes=[("Corvette Optimizer .nmscorv", "*.nmscorv"),
                       ("Corvette Optimizer .nmsship package", "*.nmsship"),
                       ("Ship Ownership .so", "*.so")])
        if not path:
            return
        target = Path(path)
        if not target.suffix:
            target = target.with_suffix(".nmscorv")
        selected = getattr(self, "selected_file", None)
        if selected:
            try:
                if target.resolve() == Path(selected).resolve():
                    messagebox.showerror("Cannot export ship", "Choose a different file name. "
                                         "The ship export cannot replace the open save file.", parent=self)
                    return
            except OSError:
                pass
        try:
            result = corvette_optimizer.export_ship(root, index, target)
        except (corvette_optimizer.CorvetteError, OSError, JsonValidationError) as exc:
            messagebox.showerror("Cannot export ship", str(exc), parent=self)
            return
        self.settings["last_ship_dir"] = str(target.parent)
        save_settings(self.settings)
        format_label = {"nmscorv": ".nmscorv (Ship + Corvette build)", "nmsship": ".nmsship package",
                        "so": ".so (Ship Ownership only)"}.get(result["format"], result["format"])
        msg = (f"Exported ship slot {result['ship_slot']} ({result['ship_name'] or 'unnamed'}) "
               f"as {format_label}: {target}")
        if result.get("unchanged"):
            msg += " The existing file already had the same data (no write)."
        if result.get("backup"):
            msg += f" Backup of the previous file: {result['backup']}."
        self.log(msg, "ok")
        messagebox.showinfo("Ship exported", msg, parent=self)

    def import_ship_file(self):
        root, index, slot = self._corvette_root_slot("Import ship")
        if root is None:
            return
        initial_dir = self.settings.get("last_ship_dir") or self.settings.get("last_json_dir", self.settings["backup_dir"])
        path = filedialog.askopenfilename(
            parent=self, title="Import a ship into the selected Starships slot", initialdir=initial_dir,
            filetypes=[("Tazmd Corvette Optimizer ship files", "*.nmscorv *.nmsship *.so *.json *.txt"),
                       ("All files", "*.*")])
        if not path:
            return
        try:
            updated, info = corvette_optimizer.import_ship_file(root, index, Path(path))
        except (corvette_optimizer.CorvetteError, OSError, JsonValidationError) as exc:
            messagebox.showerror("Cannot import ship", str(exc), parent=self)
            return
        self.settings["last_ship_dir"] = str(Path(path).parent)
        save_settings(self.settings)
        if updated == root:
            messagebox.showinfo("Ship imported", "The selected ship already matches this file. No change was made.", parent=self)
            return
        format_labels = {"nmscorv": ".nmscorv", "nmsship": ".nmsship", "so": ".so Ship Ownership",
                         "objects": "Objects JSON", "full_base": "base Objects JSON"}
        details = []
        if info.get("objects_replaced"):
            details.append(f"{info.get('object_count')} build object(s) replaced")
        if info.get("ownership_replaced"):
            details.append("ship ownership replaced")
        if info.get("base_name_updated"):
            details.append("base name updated")
        detail_text = "; ".join(details) if details else "no changes"
        msg = (f"Imported {format_labels.get(info.get('format'), info.get('format') or 'ship file')} "
               f"into ship slot {info.get('ship_slot')} ({info.get('ship_name') or 'unnamed'}): "
               f"{detail_text}. Unsaved: click SAVE to write the save file with a backup.")
        self._graph_record_index = index
        self._commit_graphical_document(updated, msg)
        if info.get("warnings"):
            msg += "\n\n" + "\n".join(info["warnings"])
        messagebox.showinfo("Ship imported", msg, parent=self)

    def _on_record_change(self, _event=None):
        if hasattr(self, "_graph_record_box") and self._graph_record_box.current() >= 0:
            self._graph_record_index = self._graph_record_box.current()
            self._show_graph_section()

    def _on_inventory_change(self, _event=None):
        if hasattr(self, "_graph_inventory_box") and self._graph_inventory_box.current() >= 0:
            self._graph_inventory_index = self._graph_inventory_box.current()
            self._graph_slot_index = 0
            self._show_graph_section()

    def _on_slot_change(self, _event=None):
        if hasattr(self, "_graph_slot_box") and self._graph_slot_box.current() >= 0:
            self._graph_slot_index = self._graph_slot_box.current()
            self._show_graph_section()

    def _apply_graphical_form(self):
        if not self._graph_fields:
            messagebox.showinfo("Save Editor", "There are no editable fields in this section.", parent=self)
            return
        try:
            root = self._editor_root()
        except JsonValidationError as exc:
            messagebox.showerror("Cannot apply changes", f"The JSON is not valid:\n\n{exc}", parent=self)
            return
        specs = [item["spec"] for item in self._graph_fields]
        values = [bool(item["var"].get()) if item["kind"] == "bool" else item["var"].get()
                  for item in self._graph_fields]
        try:
            if getattr(self, "_graph_game", "") == "schedule_one":
                from . import schedule_one
                root, changes = schedule_one.apply_fields(root, specs, values)
            else:
                root, changes = save_edit.apply_field_specs(root, specs, values)
        except (save_edit.FieldEditError, JsonValidationError) as exc:
            messagebox.showerror("Change rejected", str(exc), parent=self)
            return
        if not changes:
            messagebox.showinfo("No changes", "No value in this form changed.", parent=self)
            return
        self._commit_graphical_document(root, f"Applied {len(changes)} graphical change(s). Unsaved.")

    def _commit_graphical_document(self, root, message: str, node_pointer: str | None = None):
        self._graph_undo.append(self._editor_text())
        self._graph_undo = self._graph_undo[-50:]
        self._graph_redo.clear()
        text = save_edit.dump_document(root, indent=2) + "\n"
        self._replace_editor_text(text)
        if message:
            self.log(message, "ok")
        if self._editor_mode == "graphical":
            if node_pointer is not None:
                self._node_pointer = node_pointer
            self._refresh_graph_view(preserve_section=True)

    def _graphical_undo_redo(self, undo: bool):
        source = self._graph_undo if undo else self._graph_redo
        target = self._graph_redo if undo else self._graph_undo
        if not source:
            self.graph_status.set("Nothing to undo." if undo else "Nothing to redo.")
            return
        target.append(self._editor_text())
        text = source.pop()
        self._replace_editor_text(text)
        if self._editor_mode == "graphical":
            self._refresh_graph_view(preserve_section=True)
        self.log("Graphical undo." if undo else "Graphical redo.", "ok")

    # ---------- All values (full JSON tree) ----------
    def _on_node_search_change(self, *_args):
        if not getattr(self, "_node_ready", False):
            return
        if self._editor_mode == "graphical" and self._graph_section_id == "all":
            self._refresh_node_tree()

    def _refresh_node_tree(self):
        if not hasattr(self, "node_tree"):
            return
        children = self.node_tree.get_children()
        if children:
            self.node_tree.delete(*children)
        self._node_rows = {}
        try:
            root = self._editor_root()
        except JsonValidationError as exc:
            self.node_info.set("Fix the JSON in RAW JSON first: " + str(exc))
            return
        mapping = save_edit.default_key_map()
        rows, truncated = save_edit.iter_nodes(root, mapping, max_nodes=6000)
        needle = self.node_search_var.get().strip().casefold()
        if needle:
            shown = [r for r in rows if needle in r["label"].casefold() or needle in r["key"].casefold()
                     or needle in r["pointer"].casefold() or needle in r["preview"].casefold()
                     or needle in r["type"].casefold()]
        else:
            shown = rows
        for row in shown:
            pointer = row["pointer"]
            iid = "$" if pointer == "" else pointer
            self._node_rows[pointer] = row
            if needle or row["parent"] is None:
                parent = ""
            else:
                parent = "$" if row["parent"] == "" else row["parent"]
            text = row["key"] if row["label"] == row["key"] else f"{row['label']}  [{row['key']}]"
            try:
                self.node_tree.insert(parent, "end", iid=iid, text=text,
                                      values=(row["preview"], row["type"]),
                                      open=(not needle and row["depth"] < 2))
            except tk.TclError:
                continue
        if truncated and not needle:
            try:
                self.node_tree.insert("", "end", iid="__truncated__", text="... tree limited to 6000 fields ...",
                                      values=("use Search all values or RAW JSON", "note"))
            except tk.TclError:
                pass
        self.node_info.set(f"{len(shown)} field(s) shown. Select a field to edit its value.")
        target = "$" if self._node_pointer == "" and not needle else self._node_pointer
        if target in self._node_rows and self.node_tree.exists("$" if target == "" else target):
            iid = "$" if target == "" else target
            self.node_tree.selection_set(iid)
            self.node_tree.see(iid)
            self._load_node_editor(target)
        else:
            self._node_pointer = ""
            self.node_key_var.set("")
            self.node_value_text.configure(state="normal")
            self.node_value_text.delete("1.0", "end")

    def _on_node_select(self, _event=None):
        sel = self.node_tree.selection()
        if not sel or sel[0] == "__truncated__":
            return
        pointer = "" if sel[0] == "$" else sel[0]
        self._load_node_editor(pointer)

    def _load_node_editor(self, pointer: str):
        row = self._node_rows.get(pointer)
        if row is None:
            return
        self._node_pointer = pointer
        info = f"Path: {pointer or '/'}   \u2022   Type: {row['type']}"
        self.node_key_var.set("" if row["parent"] is None else row["key"])
        self.node_value_text.configure(state="normal")
        self.node_value_text.delete("1.0", "end")
        if row["type"] in ("object", "array"):
            self.node_value_text.insert("1.0", row["preview"])
            self.node_value_text.configure(state="disabled")
            info += "   \u2022   Use ADD CHILD; edit the contents in RAW JSON."
        else:
            self.node_value_text.insert("1.0", save_edit.node_editor_text(row["value"]))
        self.node_info.set(info)

    def _apply_node_value(self):
        if self._node_pointer not in self._node_rows:
            messagebox.showinfo("All values", "Select a field in the tree first.", parent=self)
            return
        row = self._node_rows[self._node_pointer]
        if row["type"] in ("object", "array"):
            messagebox.showinfo("All values", "This field is an object or array. Use ADD CHILD to add an item, or RAW JSON to edit its contents.", parent=self)
            return
        pointer = self._node_pointer
        text = self.node_value_text.get("1.0", "end-1c")
        try:
            root = self._editor_root()
            root, _value = save_edit.set_node_value(root, pointer, text)
        except (save_edit.FieldEditError, JsonValidationError) as exc:
            messagebox.showerror("Change rejected", str(exc), parent=self)
            return
        self._commit_graphical_document(root, f"Updated field: {pointer or '/'}. Unsaved.", node_pointer=pointer)

    def _rename_node(self):
        if self._node_pointer not in self._node_rows:
            messagebox.showinfo("All values", "Select a field in the tree first.", parent=self)
            return
        pointer = self._node_pointer
        new_key = self.node_key_var.get().strip()
        try:
            root = self._editor_root()
            root, new_pointer = save_edit.rename_node_key(root, pointer, new_key)
        except (save_edit.FieldEditError, JsonValidationError) as exc:
            messagebox.showerror("Rename rejected", str(exc), parent=self)
            return
        if new_pointer == pointer:
            return
        self._commit_graphical_document(root, f"Renamed key to {new_key}. Unsaved.", node_pointer=new_pointer)

    def _add_node_child(self):
        if self._node_pointer not in self._node_rows:
            messagebox.showinfo("All values", "Select a field in the tree first.", parent=self)
            return
        pointer = self._node_pointer
        row = self._node_rows[pointer]
        if row["type"] not in ("object", "array"):
            messagebox.showinfo("All values", "Select an object or an array to add a child to it.", parent=self)
            return
        key = ""
        if row["type"] == "object":
            key = simpledialog.askstring("Add child", "New field key:", parent=self)
            if key is None:
                return
        value_text = simpledialog.askstring(
            "Add child", "New value as JSON (examples: 123, \"text\", true, null, [1, 2], {\"a\": 1}):",
            initialvalue="null", parent=self)
        if value_text is None:
            return
        try:
            root = self._editor_root()
            root, new_pointer = save_edit.add_child_node(root, pointer, key, value_text)
        except (save_edit.FieldEditError, JsonValidationError) as exc:
            messagebox.showerror("Add child rejected", str(exc), parent=self)
            return
        self._commit_graphical_document(root, f"Added field: {new_pointer}. Unsaved.", node_pointer=new_pointer)

    def _delete_node(self):
        if self._node_pointer not in self._node_rows:
            messagebox.showinfo("All values", "Select a field in the tree first.", parent=self)
            return
        pointer = self._node_pointer
        if pointer == "":
            messagebox.showerror("Delete rejected", "The document root cannot be deleted.", parent=self)
            return
        if not messagebox.askyesno("Delete field",
                                   f"Delete this field from the save data?\n\n{pointer}\n\n"
                                   "You can use UNDO before saving.", parent=self, icon="warning"):
            return
        parent_pointer = pointer.rsplit("/", 1)[0]
        try:
            root = self._editor_root()
            root = save_edit.delete_node(root, pointer)
        except (save_edit.FieldEditError, JsonValidationError) as exc:
            messagebox.showerror("Delete rejected", str(exc), parent=self)
            return
        self._commit_graphical_document(root, f"Deleted field: {pointer}. Unsaved.", node_pointer=parent_pointer)

    def _open_node_in_raw(self):
        token = ""
        if self._node_pointer:
            try:
                parts = save_edit.split_pointer(self._node_pointer)
                token = parts[-1] if parts else ""
            except save_edit.FieldEditError:
                token = ""
        self._set_editor_mode("raw")
        if token:
            self.find_var.set(token)
            self.find_entry_focus()
            self.find_next()

    def find_entry_focus(self):
        if hasattr(self, "find_entry"):
            self.find_entry.focus_set()
            self.find_entry.selection_range(0, "end")
            self.find_entry.icursor("end")

    def _toggle_tree(self):
        if self.tree_var.get():
            self.editor_tree_frame.grid()
            self.raw_panel.grid_columnconfigure(0, weight=1, minsize=250)
            self._refresh_json_tree()
        else:
            self.editor_tree_frame.grid_remove()
            self.raw_panel.grid_columnconfigure(0, weight=0, minsize=0)

    def _expand_tree_node(self, _event=None):
        # Rows are built up front; expanding just keeps the native control behaviour.
        return

    def _editor_text(self) -> str:
        return self.json_text.get("1.0", "end-1c")

    def _schedule_editor_update(self, delay=220):
        if self._editor_after is not None:
            try:
                self.after_cancel(self._editor_after)
            except tk.TclError:
                pass
        self._editor_after = self.after(delay, self._update_editor_state)

    def _update_editor_state(self, refresh_tree=False):
        self._editor_after = None
        text = self._editor_text()
        self.json_text.tag_remove("changed", "1.0", "end")
        self.json_text.tag_remove("error", "1.0", "end")
        changed = changed_line_numbers(self.current_baseline, text)
        for line in changed:
            self.json_text.tag_add("changed", f"{line}.0", f"{line}.end+1c")
        ok, message, line, column = validate_json_text(text)
        line_count = text.count("\n") + 1
        dirty = text != self.current_baseline
        self._editor_dirty = dirty and self.selected_file is not None
        if ok:
            state = f"VALID JSON \u2022 {line_count} line(s) \u2022 {len(changed)} changed"
            if dirty:
                state += " (unsaved)"
            self.editor_state.set(state)
            self.editor_state_label.configure(fg=GREEN if not dirty else GOLD)
        else:
            self.editor_state.set(f"INVALID: {message}")
            self.editor_state_label.configure(fg="#ff7d86")
            if line:
                self.json_text.tag_add("error", f"{line}.0", f"{line}.end+1c")
                self.json_text.see(f"{line}.0")
        if refresh_tree and self.tree_var.get():
            self._refresh_json_tree()

    def _refresh_json_tree(self):
        children = self.json_tree.get_children()
        if children:
            self.json_tree.delete(*children)
        text = self._editor_text()
        if not text.strip():
            return
        try:
            value = parse_json_text(text)
        except JsonValidationError:
            return
        rows, truncated = tree_rows(value, max_rows=4000)
        for row in rows:
            parent = "" if row["parent"] == "" else row["parent"]
            try:
                self.json_tree.insert(parent, "end", iid=row["path"], text=row["key"],
                                      values=(row["value"], row["type"]), open=row["depth"] < 2)
            except tk.TclError:
                continue
        if truncated:
            self.json_tree.insert("", "end", iid="__truncated__", text="\u2026 tree display limited to 4000 rows \u2026",
                                  values=("use the raw JSON view or Compare", "note"))

    def _load_editor_text(self, text: str, path: Path | None, meta: dict | None = None):
        self.json_text.delete("1.0", "end")
        self.json_text.insert("1.0", text)
        self.json_text.edit_reset()
        self.current_baseline = text
        self.selected_file = path
        if meta:
            self._save_meta = dict(meta)
        else:
            self._save_meta = save_codec.guess_meta(path or "untitled.json", text)
        self.file_label.set(self._file_label_text(path))
        self._editor_find_matches = []
        self._editor_find_pos = -1
        self._graph_undo = []
        self._graph_redo = []
        self._node_pointer = ""
        self.json_text.see("1.0")
        self._update_editor_state(refresh_tree=True)
        if self._editor_mode == "graphical":
            self._refresh_graph_view(preserve_section=False)

    def _discard_if_dirty(self) -> bool:
        if not self._editor_dirty:
            return True
        return messagebox.askyesno("Discard changes?",
                                   "The save editor has unsaved changes. Discard them and continue?", parent=self)

    def open_save(self):
        f = filedialog.askopenfilename(
            parent=self, title="Open a save file, downloaded data file or JSON",
            initialdir=self.settings.get("last_json_dir", self.settings["backup_dir"]),
            filetypes=[("Save and JSON files", "*.hg *.json *.dat *.sav data"), ("All files", "*.*")])
        if not f:
            return
        if not self._discard_if_dirty():
            return
        self._open_save_path(Path(f))

    def open_json(self):
        """Backward-compatible name for :meth:`open_save`."""
        self.open_save()

    def _open_save_path(self, path: Path):
        try:
            info = save_edit.read_save_file(path)
            pretty = save_edit.format_document(info["text"])
        except (JsonValidationError, save_codec.SaveFormatError, OSError) as exc:
            messagebox.showerror("Cannot open save", f"{path}\n\n{exc}", parent=self)
            return False
        meta = dict(info["meta"])
        meta["source_path"] = str(path)
        try:
            from . import schedule_one
            schedule_doc = schedule_one.detect_document(save_edit.parse_document(info["text"]), path)
        except Exception:
            schedule_doc = False
        if schedule_doc:
            meta["label"] = "Schedule I JSON"
        self.settings["last_json_dir"] = str(path.parent)
        save_settings(self.settings)
        self._graph_section_id = "overview"
        self._graph_record_index = 0
        self._graph_inventory_index = 0
        self._graph_slot_index = 0
        self._load_editor_text(pretty, path, meta=meta)
        self.log(f"Opened {path.name}: {meta.get('label', info['label'])}, {info['size']} byte(s), valid JSON.", "ok")
        self._refresh_dashboard()
        return True

    def reload_editor(self):
        if not self.selected_file:
            return
        if self._editor_dirty and not messagebox.askyesno("Reload file?", "Discard unsaved changes and reload from disk?", parent=self):
            return
        section = self._graph_section_id
        if self._open_save_path(self.selected_file):
            self._graph_section_id = section
            if self._editor_mode == "graphical":
                self._refresh_graph_view(preserve_section=True)
            self.log(f"Reloaded: {self.selected_file}")

    def save_json_file(self, as_new: bool = False):
        target = self.selected_file
        meta = dict(self._save_meta) if self._save_meta else None
        if as_new or target is None:
            initial = (target.name if target else "save") if as_new else "save.json"
            f = filedialog.asksaveasfilename(
                parent=self, title="Save the edited save as", initialfile=initial,
                initialdir=str(target.parent) if target else self.settings.get("last_json_dir", self.settings["backup_dir"]),
                defaultextension=".hg" if target and target.suffix.lower() == ".hg" else ".json",
                filetypes=[("Save and JSON files", "*.hg *.json *.dat *.sav data"), ("JSON files", "*.json"), ("All files", "*.*")])
            if not f:
                return
            target = Path(f)
            if self.selected_file is None or target != self.selected_file:
                meta = None
                if target.exists() and target.is_file() and target.suffix.lower() != ".json":
                    try:
                        existing = save_codec.decode_file(target)
                        meta = {key: existing[key] for key in ("format", "encoding", "had_nul", "label")}
                    except (save_codec.SaveFormatError, OSError):
                        meta = None
                if meta is None:
                    meta = save_codec.guess_meta(target, self._editor_text())
        if not as_new and target == self.selected_file and not self._editor_dirty and target.exists():
            messagebox.showinfo("No changes", "The save has no changes to write.", parent=self)
            return
        if meta is None:
            meta = save_codec.guess_meta(target, self._editor_text())
        text = self._editor_text()
        backup_root = Path(self.settings["backup_dir"]) / "editor-backups"
        try:
            result = save_edit.save_text_file(target, text, meta, backup_root=backup_root)
        except (JsonValidationError, save_codec.SaveFormatError, OSError) as exc:
            messagebox.showerror("Save rejected", f"Nothing was saved:\n\n{exc}", parent=self)
            self._update_editor_state()
            return
        if result.get("unchanged"):
            messagebox.showinfo("No changes", "The save data is the same as the file on disk. Nothing was written.", parent=self)
            return
        try:
            saved_text = save_edit.format_document(result["text"])
        except JsonValidationError:
            saved_text = result["text"]
        self.selected_file = target
        self._save_meta = dict(result["meta"])
        self.file_label.set(self._file_label_text(target))
        self.json_text.delete("1.0", "end")
        self.json_text.insert("1.0", saved_text)
        self.json_text.edit_reset()
        self.current_baseline = saved_text
        self._editor_dirty = False
        self._update_editor_state(refresh_tree=True)
        if self._editor_mode == "graphical":
            self._refresh_graph_view(preserve_section=True)
        backup_text = str(result["backup"]) if result.get("backup") else "none (new file)"
        label = result["meta"].get("label") or meta.get("label") or "save"
        self.log(f"Saved {target} ({result['bytes']} bytes, {label}). Pre-edit backup: {backup_text}", "ok")
        self._refresh_dashboard()
        messagebox.showinfo("Saved", f"Save validated and written in its original format.\n\n{target}\n\n"
                            f"Format: {label}\nSize: {result['bytes']} byte(s)\n\nPre-edit backup:\n{backup_text}", parent=self)

    def validate_editor(self):
        ok, message, line, column = validate_json_text(self._editor_text())
        self._update_editor_state()
        if ok:
            try:
                value = parse_json_text(self._editor_text())
                summary = f"Valid JSON. Root type: {type(value).__name__}."
            except JsonValidationError as exc:
                messagebox.showerror("JSON validation failed", str(exc), parent=self)
                return
            self.log("JSON validation passed: " + summary, "ok")
            messagebox.showinfo("Valid JSON", summary, parent=self)
        else:
            self.log("JSON validation failed: " + message, "error")
            messagebox.showerror("JSON validation failed", message, parent=self)

    def _replace_editor_text(self, new_text):
        self.json_text.delete("1.0", "end")
        self.json_text.insert("1.0", new_text)
        self.json_text.mark_set("insert", "1.0")
        self.json_text.edit_separator()
        self._update_editor_state(refresh_tree=True)

    def format_editor(self):
        try:
            self._replace_editor_text(save_edit.format_document(self._editor_text()))
        except JsonValidationError as exc:
            messagebox.showerror("Cannot format", f"Fix the JSON first:\n\n{exc}", parent=self)
            return
        self.log("Formatted JSON with 2-space indentation.", "ok")

    def compact_editor(self):
        try:
            self._replace_editor_text(save_edit.compact_document_text(self._editor_text()))
        except JsonValidationError as exc:
            messagebox.showerror("Cannot compact", f"Fix the JSON first:\n\n{exc}", parent=self)
            return
        self.log("Compacted JSON to a single line.", "ok")

    def _undo_redo(self, action):
        if self._editor_mode == "graphical":
            self._graphical_undo_redo(action == "edit_undo")
            return
        if self._editor_mode == "nmse":
            return
        try:
            getattr(self.json_text, action)()
        except tk.TclError:
            return
        self._update_editor_state(refresh_tree=True)

    def find_next(self):
        query = self.find_var.get()
        if not query:
            return
        text = self._editor_text()
        try:
            matches = find_matches(text, query, case_sensitive=self.case_var.get(), use_regex=self.regex_var.get())
        except ValueError as exc:
            messagebox.showerror("Invalid search", str(exc), parent=self)
            return
        self.json_text.tag_remove("find", "1.0", "end")
        self.json_text.tag_remove("find_current", "1.0", "end")
        if not matches:
            self._editor_find_matches = []
            self._editor_find_pos = -1
            self.editor_state.set("No matches for: " + query)
            self.editor_state_label.configure(fg=GOLD)
            return
        cursor = self.json_text.index("insert")
        line, col = (int(n) for n in cursor.split("."))
        lines = text.split("\n")
        cursor_index = sum(len(l) + 1 for l in lines[:max(line - 1, 0)]) + col
        self._editor_find_pos = next((i for i, m in enumerate(matches) if m["start"] >= cursor_index), 0)
        match = matches[self._editor_find_pos]
        for m in matches:
            self.json_text.tag_add("find", f"1.0 + {m['start']} chars", f"1.0 + {m['end']} chars")
        self.json_text.tag_add("find_current", f"1.0 + {match['start']} chars", f"1.0 + {match['end']} chars")
        self.json_text.mark_set("insert", f"1.0 + {match['start']} chars")
        self.json_text.see(f"{match['line']}.{max(match['column'] - 1, 0)}")
        self._editor_find_matches = matches
        self.editor_state.set(f"Match {self._editor_find_pos + 1} of {len(matches)} \u2022 line {match['line']}, column {match['column']}")
        self.editor_state_label.configure(fg=GREEN)

    def replace_all_editor(self):
        find = self.find_var.get()
        if not find:
            return
        try:
            new_text, count = replace_all(self._editor_text(), find, self.replace_var.get(),
                                          case_sensitive=self.case_var.get(), use_regex=self.regex_var.get())
        except ValueError as exc:
            messagebox.showerror("Invalid search", str(exc), parent=self)
            return
        if not count:
            messagebox.showinfo("Replace", "No matches found.", parent=self)
            return
        self._replace_editor_text(new_text)
        self.log(f"Replaced {count} match(es).", "ok")
        messagebox.showinfo("Replace", f"Replaced {count} match(es). Review the highlighted changes, then save.", parent=self)

    def compare_editor_with_file(self):
        other_path = filedialog.askopenfilename(
            parent=self, title="Compare the editor with another save or JSON file",
            initialdir=self.settings.get("last_json_dir", self.settings["backup_dir"]),
            filetypes=[("Save and JSON files", "*.hg *.json *.dat *.sav data"), ("All files", "*.*")])
        if not other_path:
            return
        try:
            try:
                other_text = Path(other_path).read_text(encoding="utf-8-sig")
            except UnicodeError:
                other_text = save_edit.read_save_file(Path(other_path))["text"]
        except (OSError, UnicodeError, JsonValidationError, save_codec.SaveFormatError) as exc:
            messagebox.showerror("Cannot read file", str(exc), parent=self)
            return
        result = compare_texts(self._editor_text(), other_text)
        self.log("Comparison: " + result["summary"], "ok" if result["identical"] else "warn")
        body = result["diff"] or "(no differences)"
        self._show_text_dialog(f"Compare: editor vs {Path(other_path).name}", result["summary"] + "\n\n" + body)

    # ------------------------------------------------------------------ #
    # Xbox Cloud Sync
    # ------------------------------------------------------------------ #
    def _build_sync(self, page):
        self._page_header(page, "XBOX CLOUD SYNC",
                          "Xbox account detection, cloud save discovery, download, built-in Save Editor and NMSE hand-off, conflict-checked upload and restore.")
        warn = tk.Frame(page, bg=GOLD_DARK, highlightthickness=1, highlightbackground=GOLD)
        warn.pack(fill="x", pady=(0, 10))
        tk.Label(warn, text="EXPERIMENTAL \u2022 Use a test account and keep independent backups.",
                 bg=GOLD_DARK, fg=GOLD, font=_font(10, True)).pack(anchor="w", padx=12, pady=(8, 2))
        self.cloud_status_var = tk.StringVar(value="Checking cloud backend\u2026")
        tk.Label(warn, textvariable=self.cloud_status_var, bg=GOLD_DARK, fg="#f3e3b5", font=_font(9),
                 justify="left", wraplength=1000).pack(anchor="w", padx=12, pady=(0, 8))

        picker = tk.Frame(page, bg=BG)
        picker.pack(fill="x", pady=(0, 4))
        tk.Label(picker, text="Game:", bg=BG, fg=MUTED, font=_font(10)).pack(side="left", padx=(0, 6))
        self.game_box = ttk.Combobox(picker, state="readonly", width=42, font=_font(10))
        self.game_box.pack(side="left")
        self.game_box.bind("<<ComboboxSelected>>", lambda _e: self.show_game())
        self._button(picker, "ADD GAME\u2026", self.add_game, padx=12).pack(side="left", padx=8)
        self._button(picker, "REFRESH STATUS", self._refresh_cloud_status, tone="ghost", padx=12).pack(side="left", padx=4)
        self.game_ids = tk.StringVar(value="")
        tk.Label(page, textvariable=self.game_ids, bg=BG, fg=GREEN, font=_mono(9)).pack(anchor="w", pady=(0, 8))

        tk.Label(page, text="CLOUD WORKFLOW", bg=BG, fg=FAINT, font=_font(8, True)).pack(anchor="w")
        flow = tk.Frame(page, bg=BG)
        flow.pack(fill="x", pady=(4, 6))
        self._button(flow, "1. DOWNLOAD", self.download_cloud, primary=True, padx=16, pady=10).pack(side="left", padx=(0, 6))
        self._button(flow, "2. OPEN IN SAVE EDITOR", self.editor_open_download, tone="success", padx=14, pady=10).pack(side="left", padx=6)
        self._button(flow, "3. UPLOAD", lambda: self.upload_cloud("edited"), tone="danger", padx=14, pady=10).pack(side="left", padx=6)
        self._button(flow, "RESTORE ORIGINALS", lambda: self.upload_cloud("restore"), padx=14, pady=10).pack(side="left", padx=6)
        nmse_row = tk.Frame(page, bg=BG)
        nmse_row.pack(fill="x", pady=(0, 6))
        tk.Label(nmse_row, text="OR USE NMSE AS THE EDITOR:", bg=BG, fg=FAINT, font=_font(8, True)).pack(side="left", padx=(0, 10))
        self._button(nmse_row, "EXPORT TO NMSE", lambda: self.nmse_action("export"), padx=12, pady=7,
                     font_size=9).pack(side="left", padx=(0, 6))
        self._button(nmse_row, "IMPORT FROM NMSE", lambda: self.nmse_action("import"), tone="success", padx=12, pady=7,
                     font_size=9).pack(side="left", padx=6)
        self._button(nmse_row, "OPEN NMSE EDITOR", self.open_nmse_editor_page, tone="ghost", padx=12, pady=7,
                     font_size=9).pack(side="right")
        tk.Label(page, text="Close the game and let it finish syncing first. Open a downloaded save in the built-in Save Editor, "
                            "or use EXPORT TO NMSE / IMPORT FROM NMSE below. Edit and save it, then upload. Upload is refused "
                            "when the cloud save changed since download.",
                 bg=BG, fg=MUTED, font=_font(9), wraplength=1000, justify="left").pack(anchor="w", pady=(0, 8))

        notes = tk.Frame(page, bg=PANEL, highlightthickness=1, highlightbackground=LINE)
        notes.pack(fill="x", pady=(0, 10))
        tk.Label(notes, text="WHAT IS TESTED AND WHAT IS EXPERIMENTAL", bg=PANEL, fg=FG, font=_font(10, True)).pack(anchor="w", padx=12, pady=(8, 2))
        for line in (
            "Download: experimental. The original project reports a real-account download worked; this build was not tested against live Xbox services.",
            "Upload: experimental. Tested against a simulating server only; a real-account upload is not confirmed. Every upload stops on conflict and keeps a before-upload backup.",
            "Built-in games: No Man's Sky and Schedule I. No Man's Sky IDs are checked locally; Schedule I's SCID is read from Xbox Title Hub at download. For other games, ADD GAME validates the IDs. Authentication and conflict protection are never bypassed.",
        ):
            tk.Label(notes, text="\u2022 " + line, bg=PANEL, fg=MUTED, font=_font(9), wraplength=1000,
                     justify="left").pack(anchor="w", padx=14, pady=1)
        tk.Frame(notes, bg=PANEL, height=8).pack()

        tk.Label(page, text="SAFE SYNC CHECKLIST", bg=BG, fg=FAINT, font=_font(8, True)).pack(anchor="w")
        checks = tk.Frame(page, bg=BG)
        checks.pack(fill="x", pady=(4, 8))
        self.check_vars = []
        for item in sync_checklist():
            v = tk.BooleanVar(value=False)
            self.check_vars.append(v)
            tk.Checkbutton(checks, text=item, variable=v, bg=BG, fg=FG, selectcolor=PANEL,
                           activebackground=BG, activeforeground=FG, font=_font(9), anchor="w",
                           highlightthickness=0, wraplength=980, justify="left").pack(anchor="w", pady=1)
        row = tk.Frame(page, bg=BG)
        row.pack(fill="x", pady=(6, 0))
        self._button(row, "OPEN XBOX APP", lambda: self._open_path("xbox:"), padx=12).pack(side="left", padx=(0, 6))
        self._button(row, "OPEN GAMING SERVICES SETTINGS", lambda: self._open_path("ms-settings:gaming-gamemode"), padx=12).pack(side="left", padx=6)
        self._button(row, "RESET CHECKLIST", lambda: [v.set(False) for v in self.check_vars], tone="ghost", padx=12).pack(side="right")

    def _refresh_cloud_status(self):
        status = inspect_cloud_backend(Path(__file__).resolve().parents[1])
        if not status["ready"]:
            text = "Backend incomplete. Missing: " + ", ".join(status["modules_missing"] + status["scripts_missing"])
        elif not status["windows_available"]:
            text = "Cloud download and upload need Windows 10/11 with the Xbox app. They are disabled on this system. Diagnostics and local tools still work."
        else:
            text = ("Backend ready. Built-in games: No Man's Sky (Title ID 964706972) and Schedule I (Title ID 2096160122, "
                    "SCID from Xbox Title Hub at download). Conflict protection: ON. Before-upload backup: ON. "
                    "Upload verification: ON.")
        self.cloud_status_var.set(text)
        if hasattr(self, "card_values"):
            self._refresh_dashboard()

    def load_games(self, title_id=None):
        from .nms_cloud import games
        self.games = games.load()
        self.game_box["values"] = [g["name"] for g in self.games]
        index = next((i for i, g in enumerate(self.games) if g["title_id"] == title_id), 0)
        self.game_box.current(index)
        self.show_game()

    def show_game(self):
        if not self.games:
            return
        index = self.game_box.current()
        if index < 0:
            index = 0
        from .nms_cloud import games as cloud_games
        g = self.games[index]
        if g["title_id"] == cloud_games.NMS["title_id"]:
            problems = validate_target(g["title_id"], g["scid"])
            check = "SCID / Title ID valid for No Man's Sky" if not problems else "CHECK: " + "; ".join(problems)
        elif g["title_id"] == cloud_games.SCHEDULE_I["title_id"]:
            check = "Built-in Schedule I \u2022 experimental"
            if not g.get("scid"):
                check += " \u2022 SCID read from Xbox Title Hub at download"
        else:
            check = "Other game \u2022 experimental"
        pfn = g.get("pfn") or "read from Xbox at sign-in"
        scid = g.get("scid") or "read from Xbox Title Hub at download"
        self.game_ids.set(f"SCID: {scid}   \u2022   Title ID: {g['title_id']}   \u2022   PFN: {pfn}   \u2022   {check}")

    def _cloud_windows_guard(self, action: str) -> bool:
        if os.name != "nt":
            messagebox.showerror("Windows only", f"{action} needs Windows 10/11 and the Xbox app.", parent=self)
            return False
        return True

    def add_game(self):
        if not self._cloud_windows_guard("Adding a game"):
            return
        if self.cloud_busy:
            return
        text = simpledialog.askstring("Add game", "Part of the game's name (it must be in your Xbox history):", parent=self)
        if not text or not text.strip():
            return
        self.cloud_busy = True
        self.log("Searching your Xbox game history\u2026")
        dest = self.settings["backup_dir"]

        def work():
            from .nms_cloud import games
            return games.search(dest, text, lambda m: self.after(0, lambda: self.log(str(m))))

        def done(found, error):
            self.cloud_busy = False
            if error:
                info = describe_error(error)
                messagebox.showerror("Search failed", f"{info['message']}\n\n{info['detail']}", parent=self)
            elif not found:
                messagebox.showinfo("No match", "No game in your Xbox history matches that name.", parent=self)
            else:
                self.pick_game(found)

        self._run_task(work, done, "Searching Xbox game history\u2026")

    def pick_game(self, found):
        win = tk.Toplevel(self)
        win.title("Choose a game")
        win.configure(bg=BG)
        win.transient(self)
        win.geometry("640x420")
        tk.Label(win, text="Games in your Xbox history", bg=BG, fg=FG, font=_font(13, True)).pack(anchor="w", padx=14, pady=(14, 6))
        box = tk.Listbox(win, bg=PANEL, fg=FG, selectbackground=GREEN_DARK, selectforeground=WHITE,
                         font=_mono(10), relief="flat", highlightthickness=1, highlightbackground=LINE)
        for g in found:
            box.insert("end", f"{g['name']}  ({g['title_id']})")
        box.pack(fill="both", expand=True, padx=14, pady=6)
        box.selection_set(0)

        def choose():
            if not box.curselection():
                return
            game = dict(found[box.curselection()[0]])
            for key, label in (("scid", "SCID"), ("pfn", "package family name")):
                if not game.get(key):
                    value = simpledialog.askstring("Missing value", f"Xbox did not give the {label} for this game. Enter it:", parent=win)
                    if not value:
                        return
                    game[key] = value
            try:
                from .nms_cloud import games
                saved = games.add(game)
            except ValueError as exc:
                messagebox.showerror("Not added", str(exc), parent=win)
                return
            win.destroy()
            self.load_games(saved["title_id"])
            self.log(f"Added game: {saved['name']} (Title ID {saved['title_id']})", "ok")

        self._button(win, "ADD SELECTED GAME", choose, primary=True).pack(pady=(4, 14))
        win.bind("<Return>", lambda _e: choose())
        win.grab_set()

    def _download_confirm(self, game, tag):
        return self._call_ui_sync(lambda: messagebox.askyesno(
            "Confirm account", f"Download {game['name']} cloud saves for {tag}?\n\n"
                               "Close the game and let it finish syncing first.", parent=self))

    def download_cloud(self):
        if not self._cloud_windows_guard("Cloud download"):
            return
        if self.cloud_busy:
            return
        if not self.games or self.game_box.current() < 0:
            self.load_games()
        index = self.game_box.current()
        game = self.games[index if index >= 0 else 0]
        dest = Path(self.settings["backup_dir"])
        self.cloud_busy = True
        self.log(f"Signing in through the Xbox app for {game['name']}\u2026")
        log = lambda m: self.after(0, lambda: self.log(str(m)))

        def work():
            from .nms_cloud.download import download
            return download(game, dest, lambda tag: self._download_confirm(game, tag), log)

        def done(result, error):
            self.cloud_busy = False
            if error:
                info = describe_error(error)
                self.log(f"Cloud download failed: {info['code']} {info['detail']}", "error")
                messagebox.showerror("Cloud download failed", f"{info['message']}\n\n{info['detail']}", parent=self)
            elif result:
                folder, count = result
                self.log(f"Verified cloud download: {folder} ({count} containers)", "ok")
                messagebox.showinfo("Download complete",
                                    f"Downloaded {count} cloud container(s).\n\n{folder}\n\n"
                                    "Click 2. OPEN IN SAVE EDITOR to edit the download, or use EXPORT TO NMSE in the Save Editor tab.", parent=self)
            else:
                self.log("Download cancelled.", "warn")

        self._run_task(work, done, "Downloading Xbox cloud saves\u2026")

    def _upload_confirm(self, text):
        return self._call_ui_sync(lambda: messagebox.askyesno(
            "Write to Xbox cloud?", text + "\n\nIs the game closed, and do you want to write this?", parent=self,
            icon="warning"))

    def upload_cloud(self, mode):
        if not self._cloud_windows_guard("Cloud upload"):
            return
        if self.cloud_busy:
            return
        root = Path(self.settings["backup_dir"])
        downloads = root / "xbox-cloud" / "downloads"
        folder = filedialog.askdirectory(parent=self, title="Choose a download folder", initialdir=downloads)
        if not folder:
            return
        self.cloud_busy = True
        label = "Upload edited files" if mode == "edited" else "Restore original files"
        log = lambda m: self.after(0, lambda: self.log(str(m)))

        def work():
            from .nms_cloud.upload import upload
            return upload(folder, mode, root, self._upload_confirm, log)

        def done(journal, error):
            self.cloud_busy = False
            if error:
                info = describe_error(error)
                self.log(f"Cloud upload failed: {info['code']} {info['detail']}", "error")
                messagebox.showerror("Cloud upload failed",
                                     f"{info['message']}\n\n{info['detail']}\n\n"
                                     "Nothing is deleted. Check the upload journal under xbox-cloud/uploads.", parent=self)
            elif journal:
                note = "Uploaded and read back from Xbox cloud. Verification passed."
                if journal.get("lock_release_failed"):
                    note += " The cloud lock was not released; see the journal."
                self.log(note, "ok")
                messagebox.showinfo("Upload verified",
                                    f"{note}\n\nOutcome: {journal.get('outcome')}\n"
                                    f"Before-upload backup: {journal.get('before')}\n"
                                    f"After-upload snapshot: {journal.get('after', 'not made')}", parent=self)
            else:
                self.log(f"{label} cancelled.", "warn")

        self._run_task(work, done, f"{label}\u2026")

    # ------------------------------------------------------------------ #
    # Built-in editor hand-off and save tools
    # ------------------------------------------------------------------ #
    def _pick_download_folder(self, title="Choose a download folder"):
        initial = Path(self.settings["backup_dir"]) / "xbox-cloud" / "downloads"
        chosen = getattr(self, "_nmse_download_folder", None)
        if chosen and Path(chosen).is_dir():
            initial = Path(chosen)
        return filedialog.askdirectory(parent=self, title=title, initialdir=initial)

    def _remember_nmse_folder(self, folder):
        self._nmse_download_folder = Path(folder)
        self.settings["last_nmse_download"] = str(self._nmse_download_folder)
        save_settings(self.settings)
        self._refresh_nmse_panel()

    def choose_nmse_folder(self):
        folder = self._pick_download_folder("Choose a cloud download folder for NMSE")
        if not folder:
            return
        self._remember_nmse_folder(folder)
        self._set_nmse_editor_text(self._nmse_intro_text() + f"\nSelected download:\n{folder}\n")
        self.log(f"NMSE download folder: {folder}", "ok")

    def open_nmse_editor_page(self):
        self._show_page("editor")
        self._set_editor_mode("nmse")

    def open_nmse_export_folder(self):
        folder = self._nmse_download_folder
        if not folder:
            messagebox.showinfo("Choose a download",
                                "Click CHOOSE DOWNLOAD and select a cloud download folder first.", parent=self)
            return
        out = Path(folder) / "nmse"
        if not out.is_dir():
            messagebox.showinfo("Export first",
                                f"No nmse folder exists yet in:\n\n{folder}\n\nClick 1. EXPORT TO NMSE first.", parent=self)
            return
        self._open_path(out)

    def _set_nmse_editor_text(self, text: str):
        if not hasattr(self, "nmse_editor_text"):
            return
        self.nmse_editor_text.configure(state="normal")
        self.nmse_editor_text.delete("1.0", "end")
        self.nmse_editor_text.insert("end", text)
        self.nmse_editor_text.configure(state="disabled")

    def _set_nmse_text_both(self, text: str):
        self._set_nmse_editor_text(text)
        if hasattr(self, "nms_text"):
            self._set_nms_text(text)

    def nmse_action(self, action, folder=None):
        from .nms_cloud import nmse
        if folder is None:
            folder = self._nmse_download_folder
        if not folder:
            folder = self._pick_download_folder("Choose a cloud download folder for NMSE")
            if not folder:
                return
        try:
            folder = str(Path(folder).resolve())
            self._remember_nmse_folder(folder)
            if action == "export":
                out = nmse.export(folder)
                text = ("Exported decoded saves for NMSE.\n\n"
                        f"Download: {folder}\nNMSE folder: {out}\n\n"
                        "In NMSE, open this folder:\n"
                        f"{out}\n\n"
                        "Edit and save there, then click 2. COMPARE ORIGINAL VS MODIFIED and 3. IMPORT EDITED SAVES.")
                self._set_nmse_text_both(text)
                self.log(f"Exported decoded saves for NMSE: {out}", "ok")
                messagebox.showinfo("Exported for NMSE",
                                    f"In NMSE, open this folder:\n\n{out}\n\n"
                                    "Edit and save there, then use IMPORT EDITED SAVES in the NMSE editor.", parent=self)
                self._open_path(out)
            elif action == "compare":
                report = nmse.compare(folder)
                text = nmse.render_compare_text(report)
                self._set_nmse_text_both(text)
                self.log(f"NMSE comparison: {len(report['changed'])} changed, {len(report['missing'])} missing, "
                         f"{len(report['invalid_json'])} invalid JSON file(s).",
                         "ok" if report["can_import"] else "warn")
                self._show_text_dialog("Compare original vs modified", text)
            elif action == "import":
                report = nmse.compare(folder)
                if report["missing"]:
                    message = "Files are missing from the nmse folder:\n\n" + "\n".join(report["missing"])
                    self._set_nmse_text_both(nmse.render_compare_text(report))
                    messagebox.showerror("Files missing", message, parent=self)
                    return
                if report["invalid_json"]:
                    first = report["invalid_json"][0]
                    messagebox.showerror("Invalid JSON in NMSE edit",
                                         f"{first['relative']}\n\n{first['error']}\n\nNothing was imported. Fix the file in NMSE and save again.",
                                         parent=self)
                    return
                if not report["changed"]:
                    messagebox.showinfo("No changes", "NMSE has not changed any file. Did you save in NMSE?", parent=self)
                    return
                lines = [f"{item['relative']}  ({item['original_size']} -> {item['edited_size']} bytes)"
                         for item in report["files"] if item["changed"]]
                if not messagebox.askyesno("Import NMSE edits",
                                           "Import these changed files into the download?\n\n" + "\n".join(lines) +
                                           "\n\nA timestamped backup of the original files is created first. Continue?",
                                           parent=self, icon="warning"):
                    return
                result = nmse.import_edits_detailed(folder)
                text = ("NMSE edits imported:\n" + "\n".join(f"  {name}" for name in result["changed"]) +
                        f"\n\nBackup: {result['backup']}")
                self._set_nmse_text_both(text)
                self.log("NMSE edits imported: " + ", ".join(result["changed"]) + f" (backup: {result['backup']})", "ok")
                messagebox.showinfo("Imported", "Imported:\n" + "\n".join(result["changed"]) +
                                    f"\n\nEditable-file backup:\n{result['backup']}\n\nNow click 3. UPLOAD and pick the same download.", parent=self)
            else:
                raise ValueError(f"Unknown NMSE action: {action}")
            self._refresh_nmse_panel()
        except Exception as exc:
            self.log(f"NMSE {action} failed: {exc}", "error")
            messagebox.showerror(f"NMSE {action} failed", redact(exc), parent=self)

    def locate_nmse(self):
        path = filedialog.askopenfilename(parent=self, title="Locate No Man's Sky Save Editor (NMSE)",
                                          initialdir=self.settings.get("nmse_dir", str(Path.home())),
                                          filetypes=[("Windows applications", "*.exe"), ("All files", "*.*")])
        if not path:
            return
        ok, message = self._validate_nmse_path(path)
        if not ok:
            messagebox.showerror("Invalid NMSE executable", message, parent=self)
            return
        self.settings["nmse_executable"] = path
        self.settings["nmse_dir"] = str(Path(path).parent)
        save_settings(self.settings)
        self._refresh_nmse_panel()
        self.log(f"NMSE executable configured: {path}", "ok")
        if "does not contain" in message:
            messagebox.showwarning("Check the file", message, parent=self)
        self._refresh_dashboard()

    @staticmethod
    def _validate_nmse_path(path):
        from .nms_cloud import nmse
        return nmse.validate_executable(path)

    def detect_nmse_action(self):
        from .nms_cloud import nmse
        extra = [self.settings.get("nmse_executable", "")]

        def work():
            return nmse.detect_nmse(extra)

        def done(found, error):
            if error:
                messagebox.showerror("NMSE detection failed", str(error), parent=self)
                return
            if not found:
                messagebox.showinfo("NMSE not detected",
                                    "No NMSE executable was found in the usual folders.\n\n"
                                    "Install NMSE from its official releases page, then use LOCATE NMSE EXECUTABLE.", parent=self)
                return
            if len(found) == 1:
                chosen = found[0]
            else:
                chosen = self._choose_nmse(found)
            if chosen:
                self.settings["nmse_executable"] = str(chosen)
                self.settings["nmse_dir"] = str(chosen.parent)
                save_settings(self.settings)
                self._refresh_nmse_panel()
                self.log(f"NMSE detected: {chosen}", "ok")
                self._refresh_dashboard()

        self._run_task(work, done, "Detecting NMSE\u2026")

    def _choose_nmse(self, found):
        labels = [str(p) for p in found]
        result = self._choose_dialog("NMSE executables found", "Choose the NMSE executable to use:", labels,
                                     confirm_label="USE THIS NMSE")
        if result["index"] is None:
            return None
        return found[result["index"]]

    def launch_nmse(self):
        path = self.settings.get("nmse_executable", "")
        ok, message = self._validate_nmse_path(path)
        if not ok:
            messagebox.showinfo("NMSE not configured", message + "\n\nUse LOCATE NMSE EXECUTABLE first.", parent=self)
            return
        try:
            subprocess.Popen([path], cwd=str(Path(path).parent))
            self.log(f"Launched NMSE: {path}", "ok")
            self._set_nmse_editor_text(
                self._nmse_intro_text() + f"\nLaunched NMSE: {path}\n"
                "Open the exported nmse folder in NMSE, edit and save, then import here.\n")
        except Exception as exc:
            messagebox.showerror("Could not launch NMSE", redact(exc), parent=self)

    def _browse_schedule_one_slot(self):
        from . import schedule_one
        initial = self.settings.get("last_schedule_one_dir") or str(schedule_one.save_root())
        if not Path(initial).is_dir():
            initial = self.settings["backup_dir"]
        folder = filedialog.askdirectory(parent=self, title="Choose a Schedule I SaveGame folder", initialdir=initial)
        if not folder:
            return None
        slot = schedule_one.slot_folder(folder)
        if slot is None:
            messagebox.showinfo("Choose a save slot",
                                "Choose the SaveGame_N folder that contains Game.json or Money.json.", parent=self)
            return None
        self.settings["last_schedule_one_dir"] = str(slot)
        save_settings(self.settings)
        return slot

    def open_schedule_one_save(self):
        """Find local Schedule I PC saves and open one JSON file in the built-in editor."""
        from . import schedule_one
        saves = schedule_one.find_local_saves()
        chosen = None
        if saves:
            result = self._choose_dialog(
                "Open a Schedule I save",
                f"Local Schedule I saves were found in {schedule_one.save_root()}. Close the game first. "
                "Choose a save slot, or browse for a SaveGame_N folder.",
                [schedule_one.describe_slot(save) for save in saves],
                confirm_label="CHOOSE SAVE",
                extra_buttons=[("BROWSE FOR FOLDER\u2026", "browse")],
            )
            if result["extra"] == "browse":
                chosen = self._browse_schedule_one_slot()
            elif result["index"] is not None:
                chosen = saves[result["index"]]["path"]
        else:
            messagebox.showinfo(
                "Schedule I saves",
                "No local Schedule I saves were found in:\n\n" + str(schedule_one.save_root()) +
                "\n\nUse Browse to choose a SaveGame_N folder, or OPEN SAVE to choose any JSON file.",
                parent=self)
            chosen = self._browse_schedule_one_slot()
        if not chosen:
            return
        choices = schedule_one.file_choices(chosen)
        if not choices:
            messagebox.showinfo("No Schedule I files", f"No .json files were found in:\n\n{chosen}", parent=self)
            return
        result = self._choose_dialog(
            "Open a Schedule I file",
            "Choose a file to edit. Money, Rank, Time, Game, the player inventory and Metadata have built-in forms. "
            "Every file can also be edited through All values or RAW JSON.",
            [choice["label"] for choice in choices], confirm_label="OPEN IN SAVE EDITOR")
        if result["index"] is None:
            return
        if not self._discard_if_dirty():
            return
        path = choices[result["index"]]["path"]
        if self._open_save_path(path):
            self._set_editor_mode("graphical")
            self._show_page("editor")

    def editor_open_download(self):
        """Open one editable save file from a cloud download in the built-in editor."""
        folder = self._pick_download_folder("Choose a cloud download folder")
        if not folder:
            return
        try:
            from .nms_cloud import workspaces
            workspace, _backup = workspaces.load(folder)
        except Exception as exc:
            messagebox.showerror("Cannot open download", redact(exc), parent=self)
            return
        candidates: list[tuple[str, Path]] = []
        for container in workspace.get("containers", []):
            for item in container.get("files", []):
                path = Path(folder) / item["path"]
                try:
                    info = save_edit.read_save_file(path)
                except Exception:
                    continue
                candidates.append((f"{container['name']} / {item['name']}   [{info['label']}]", path))
        if not candidates:
            messagebox.showinfo("No editable save",
                                "No editable file in this download could be decoded as a save or JSON file.", parent=self)
            return
        result = self._choose_dialog("Open a downloaded save",
                                     "Choose the save file to open in the built-in Save Editor:",
                                     [label for label, _path in candidates], confirm_label="OPEN IN SAVE EDITOR")
        if result["index"] is None:
            return
        if not self._discard_if_dirty():
            return
        path = candidates[result["index"]][1]
        if self._open_save_path(path):
            self._set_editor_mode("graphical")
            self._show_page("editor")

    def inspect_save_file_dialog(self):
        f = filedialog.askopenfilename(parent=self, title="Inspect a save file",
                                       initialdir=self.settings.get("last_json_dir", self.settings["backup_dir"]),
                                       filetypes=[("Save and JSON files", "*.hg *.json *.dat *.sav data"), ("All files", "*.*")])
        if not f:
            return
        try:
            info = save_edit.read_save_file(Path(f))
            root = save_edit.parse_document(info["text"])
            text = save_edit.summarize_document(root, meta=info["meta"])
        except Exception as exc:
            messagebox.showerror("Inspect failed", redact(exc), parent=self)
            return
        self._set_nms_text(text)
        self.log(f"Inspected save file: {Path(f).name} ({info['label']}, {info['size']} bytes).", "ok")
        self._show_text_dialog(f"Inspect: {Path(f).name}", text)

    def _set_nms_text(self, text: str):
        self.nms_text.configure(state="normal")
        self.nms_text.delete("1.0", "end")
        self.nms_text.insert("end", text)
        self.nms_text.configure(state="disabled")

    # ------------------------------------------------------------------ #
    # Save Tools (built-in decoder, editor hand-off and diagnostics)
    # ------------------------------------------------------------------ #
    def _build_nms(self, page):
        self._page_header(page, "SAVE TOOLS",
                          "Inspect encoded save files, open No Man's Sky or Schedule I saves in the built-in graphical Save "
                          "Editor, use NMSE as an external editor, validate JSON and scan decoded saves.")
        row = tk.Frame(page, bg=BG)
        row.pack(fill="x", pady=(0, 4))
        self._button(row, "OPEN SAVE IN EDITOR", self.open_save, primary=True).pack(side="left", padx=(0, 6))
        self._button(row, "OPEN DOWNLOAD IN EDITOR", self.editor_open_download, tone="success").pack(side="left", padx=6)
        self._button(row, "INSPECT SAVE FILE", self.inspect_save_file_dialog, tone="gold").pack(side="left", padx=6)
        self._button(row, "OPEN NMSE EDITOR", self.open_nmse_editor_page).pack(side="left", padx=6)
        self._button(row, "OPEN DOWNLOADS", self.open_downloads_folder, tone="ghost").pack(side="right")
        row2 = tk.Frame(page, bg=BG)
        row2.pack(fill="x", pady=(4, 0))
        self._button(row2, "OPEN SCHEDULE I SAVE\u2026", self.open_schedule_one_save, tone="gold", padx=12, pady=6,
                     font_size=8).pack(side="left", padx=(0, 8))
        tk.Label(row2, text="Finds SaveGame_1 to SaveGame_5 in %USERPROFILE%/AppData/LocalLow/TVGS/Schedule I/Saves. "
                            "Money, Rank, Time, Game, Metadata and player cash get graphical forms.",
                 bg=BG, fg=MUTED, font=_font(8), justify="left", wraplength=760, anchor="w").pack(
            side="left", fill="x", expand=True)
        self.tools_hint = tk.StringVar(
            value="Built-in decoder: Xbox HGSAVEV2, NMS LZ4 stream, raw LZ4, plain JSON and JSON files. "
                  "Schedule I JSON saves open directly. Edits are saved in the same format with a backup.")
        tk.Label(page, textvariable=self.tools_hint, bg=BG, fg=MUTED, font=_mono(9), anchor="w",
                 wraplength=1000).pack(fill="x", pady=(2, 8))

        tk.Label(page, text="DECODED SAVE DIAGNOSTICS", bg=BG, fg=FAINT, font=_font(8, True)).pack(anchor="w")
        flow = tk.Frame(page, bg=BG)
        flow.pack(fill="x", pady=(4, 8))
        self._button(flow, "VALIDATE JSON", self.validate_nms_json, padx=12, pady=7, font_size=9).pack(side="left", padx=(0, 6))
        self._button(flow, "SCAN DECODED SAVE FOLDER", self.scan_nms_folder, primary=True, padx=12, pady=7,
                     font_size=9).pack(side="left", padx=6)
        self._button(flow, "OPEN SCAN FOLDER", self.open_nms_scan_folder, padx=12, pady=7, font_size=9).pack(side="left", padx=6)
        self._button(flow, "SAVE DIAGNOSTICS REPORT", self.save_nms_report, padx=12, pady=7, font_size=9).pack(side="left", padx=6)
        self.nms_report = None
        self.nms_scan_folder = None
        frame, self.nms_text = self._scrolled_text(page, height=16, mono=True, wrap="word")
        frame.pack(fill="both", expand=True)
        self.nms_text.configure(state="normal")
        self.nms_text.insert("end", self._nms_intro_text())
        self.nms_text.configure(state="disabled")

    def _nms_intro_text(self):
        return (
            "BUILT-IN WORKFLOW (NO SEPARATE EDITOR)\n"
            "1. Download a verified Xbox cloud backup in Xbox Cloud Sync.\n"
            "2. Click OPEN DOWNLOAD IN EDITOR (or OPEN SAVE IN EDITOR) and choose a save file. For a local Schedule I "
            "PC save, click OPEN SCHEDULE I SAVE.\n"
            "3. Use the GRAPHICAL sections or RAW JSON to edit. Click SAVE (or APPLY CHANGES first).\n"
            "   XCSE decodes the file, validates it, makes a timestamped backup and writes it back in the same format.\n"
            "4. Use Xbox Cloud Sync -> 3. UPLOAD and pick the same download. Upload checks for cloud changes first.\n"
            "5. Validate JSON or scan a decoded save folder with read-only diagnostics at any time.\n\n"
            "NMSE EDITOR WORKFLOW (OPTIONAL EXTERNAL EDITOR)\n"
            "Open Save Editor -> NMSE or click OPEN NMSE EDITOR. Configure or detect an installed NMSE executable, "
            "choose a download, click 1. EXPORT TO NMSE, open the nmse folder in NMSE, edit and save, click "
            "2. COMPARE ORIGINAL VS MODIFIED, then 3. IMPORT EDITED SAVES. Import makes a verified backup first.\n"
            "NMSE is a separate AGPL-3.0 project and is not bundled or redistributed by XCSE.\n\n"
            "BUILT-IN SAVE EDITOR\n"
            "Opens Xbox HGSAVEV2, NMS LZ4 stream, raw LZ4 blocks, plain JSON save payloads and ordinary JSON files.\n"
            "The graphical sections cover save overview, player values and currencies, starships, multi-tools, "
            "inventories, settlements, frigates, exocraft, companions and every field through All values.\n"
            "Unknown fields stay in the save. Obfuscated game keys are matched with the built-in key map.\n"
            "A backup of the current file is always made before a save is written.\n\n"
            "SCHEDULE I SAVE SUPPORT\n"
            "Schedule I keeps each slot in SaveGame_1 to SaveGame_5 as plain JSON files. OPEN SCHEDULE I SAVE finds "
            "local PC saves in %USERPROFILE%/AppData/LocalLow/TVGS/Schedule I/Saves. The graphical forms edit Money, "
            "Rank, Time, Game, Metadata and player cash; every other field is in All values and RAW JSON.\n"
        )

    def open_downloads_folder(self):
        folder = Path(self.settings["backup_dir"]) / "xbox-cloud" / "downloads"
        folder.mkdir(parents=True, exist_ok=True)
        self._open_path(folder)

    def validate_nms_json(self):
        folder = filedialog.askdirectory(parent=self, title="Choose a folder of decoded JSON files",
                                         initialdir=self.settings.get("last_nms_scan", self.settings["backup_dir"]))
        if not folder:
            return
        files = sorted(p for p in Path(folder).rglob("*.json") if p.is_file())
        if not files:
            messagebox.showinfo("No JSON files", "No .json files were found in that folder.", parent=self)
            return
        good, bad = 0, []
        for p in files:
            try:
                save_edit.parse_document(p.read_text(encoding="utf-8-sig"))
                ok, message = True, ""
            except (OSError, UnicodeError, JsonValidationError) as exc:
                ok, message = False, str(exc)
            if ok:
                good += 1
            else:
                bad.append((p, message))
        lines = [f"XCSE \u2014 JSON VALIDATION", "=" * 30, f"Folder: {folder}", f"Files checked: {len(files)}",
                 f"Valid JSON: {good}", f"Invalid JSON: {len(bad)}", ""]
        for p, message in bad[:100]:
            lines.append(f"[INVALID] {p.relative_to(folder)}: {message}")
        if not bad:
            lines.append("Every JSON file is readable and has no duplicate keys.")
        self._set_nms_text("\n".join(lines))
        self.log(f"JSON validation: {good}/{len(files)} file(s) valid.", "ok" if not bad else "warn")
        if bad:
            self._show_text_dialog("JSON validation problems", "\n".join(lines))
        else:
            messagebox.showinfo("JSON valid", f"All {good} JSON file(s) are valid.", parent=self)

    def scan_nms_folder(self):
        folder = filedialog.askdirectory(parent=self, title="Choose decoded No Man's Sky JSON folder",
                                         initialdir=self.settings.get("last_nms_scan", self.settings["backup_dir"]))
        if not folder:
            return
        try:
            from .nms_cloud import repair
            report = repair.scan_folder(folder)
        except Exception as exc:
            messagebox.showerror("NMS scan failed", str(exc), parent=self)
            return
        self.nms_report = report
        self.nms_scan_folder = Path(folder)
        self.settings["last_nms_scan"] = folder
        save_settings(self.settings)
        self._set_nms_text(repair.render_text(report))
        self.log(f"NMS diagnostics complete: {report['files_scanned']} files, {report['findings']} findings.", "ok")

    def open_nms_scan_folder(self):
        if not self.nms_scan_folder or not self.nms_scan_folder.is_dir():
            messagebox.showinfo("No scan folder", "Run a decoded-save scan first.", parent=self)
            return
        self._open_path(self.nms_scan_folder)

    def save_nms_report(self):
        if not self.nms_report:
            messagebox.showinfo("No report", "Run a decoded-save scan first.", parent=self)
            return
        path = filedialog.asksaveasfilename(parent=self, title="Save NMS diagnostics report", defaultextension=".json",
                                            initialfile="XCSE_NMS_Diagnostics.json",
                                            filetypes=[("JSON report", "*.json"), ("Text report", "*.txt")])
        if not path:
            return
        try:
            from .nms_cloud import repair
            if path.lower().endswith(".txt"):
                Path(path).write_text(repair.render_text(self.nms_report), encoding="utf-8")
            else:
                repair.write_report(self.nms_report, path)
        except Exception as exc:
            messagebox.showerror("Report failed", redact(exc), parent=self)
            return
        self.log(f"Saved NMS diagnostics report: {path}", "ok")
        messagebox.showinfo("Report saved", path, parent=self)

    # ------------------------------------------------------------------ #
    # Settlement Repair & Recovery
    # ------------------------------------------------------------------ #
    def _build_settlement(self, page):
        self._page_header(page, "SETTLEMENT REPAIR & RECOVERY",
                          "Investigate and repair stale or conflicting settlement ownership that can cause "
                          "\u201cSettlement Control Unavailable / Management Position Not Vacant\u201d.")
        warn = tk.Frame(page, bg=PANEL, highlightthickness=1, highlightbackground=LINE)
        warn.pack(fill="x", pady=(0, 8))
        tk.Label(warn, text="GUARDED REPAIR", bg=PANEL, fg=GOLD, font=_font(9, True)).pack(anchor="w", padx=12, pady=(8, 2))
        tk.Label(warn, text=("Only an existing Owner object inside one selected SettlementStatesV2 record is changed, "
                             "after a before/after preview and your explicit confirmation. XCSE creates a verified timestamped "
                             "backup, writes atomically and re-checks the whole document. It never deletes settlement records, "
                             "never creates missing fields and never edits stats, buildings, missions or inventory."),
                 bg=PANEL, fg=MUTED, font=_font(9), justify="left", wraplength=1000).pack(anchor="w", padx=12, pady=(0, 8))
        row = tk.Frame(page, bg=BG)
        row.pack(fill="x", pady=(0, 4))
        self._button(row, "INSPECT DECODED SAVE FOLDER", self.inspect_settlement_folder, primary=True).pack(side="left", padx=(0, 6))
        self._button(row, "REPAIR SELECTED SETTLEMENT OWNER\u2026", self.repair_settlement_owner, tone="gold").pack(side="left", padx=6)
        self._button(row, "SAVE RECOVERY REPORT", self.save_settlement_report).pack(side="left", padx=6)
        self._button(row, "OPEN FOLDER", self.open_settlement_folder, tone="ghost").pack(side="right")
        row2 = tk.Frame(page, bg=BG)
        row2.pack(fill="x", pady=(0, 8))
        self._button(row2, "COMPARE BACKUP WITH CURRENT\u2026", self.compare_settlement_backup, padx=12, pady=6, font_size=8).pack(side="left", padx=(0, 6))
        self._button(row2, "RESTORE FROM SETTLEMENT BACKUP\u2026", self.restore_settlement_backup, padx=12, pady=6, font_size=8).pack(side="left", padx=6)
        self._button(row2, "CLEAR VIEW", self._clear_settlement_text, tone="ghost", padx=12, pady=6, font_size=8).pack(side="right")
        self.settlement_report = None
        self.settlement_folder = None
        frame, self.settlement_text = self._scrolled_text(page, height=15, mono=True, wrap="word")
        frame.pack(fill="both", expand=True)
        self.settlement_text.configure(state="normal")
        self.settlement_text.insert("end", self._settlement_intro_text())
        self.settlement_text.configure(state="disabled")

    def _settlement_intro_text(self):
        return (
            "HOW TO USE\n"
            "1. Open your downloaded save in Save Editor. Use SAVE AS\u2026 with a .json file name to write a decoded "
            "copy, or use a folder that already has decoded JSON saves.\n"
            "2. Inspect the decoded JSON folder. XCSE lists player identities from UsedDiscoveryOwnersV2 and every "
            "SettlementStatesV2 record with its Owner status.\n"
            "3. Choose Repair selected settlement owner. Pick the record to repair, then align its existing Owner "
            "fields with a player identity from this save, or enter values manually.\n"
            "4. Review the before/after preview and warnings. Confirm to apply.\n"
            "5. XCSE backs up the JSON file, writes atomically, and validates that only that Owner object changed.\n"
            "6. Open the repaired JSON in Save Editor and use SAVE AS\u2026 to write it back to your downloaded save file "
            "(use the same file name as the downloaded file). Test in game before uploading to Xbox cloud.\n\n"
            "WHAT IS VERIFIED\n"
            "Save structure was checked against NMSE (SettlementLogic.cs, SaveSlotManager.cs, MainStatsPanel.cs) and "
            "MBINCompiler (GcSettlementState.cs, GcDiscoveryOwner.cs): PlayerStateData.SettlementStatesV2 records hold "
            "an Owner object (LID, UID, USN, PTK, TS); CommonStateData.UsedDiscoveryOwnersV2 lists the save owner's own "
            "identities; NMSE treats a settlement as yours when Owner LID, UID or USN matches an identity there.\n\n"
            "WHAT IS NOT CLAIMED\n"
            "The exact internal cause of \u201cManagement Position Not Vacant\u201d is not documented by the game. A mismatched "
            "Owner is a legitimate, inspectable cause of lost control. If no existing Owner object exists, or the save "
            "has no player identity to compare with, XCSE explains why and leaves the save unchanged.\n"
        )

    def _clear_settlement_text(self):
        self.settlement_text.configure(state="normal")
        self.settlement_text.delete("1.0", "end")
        self.settlement_text.insert("1.0", self._settlement_intro_text())
        self.settlement_text.configure(state="disabled")

    def _set_settlement_text(self, text: str):
        self.settlement_text.configure(state="normal")
        self.settlement_text.delete("1.0", "end")
        self.settlement_text.insert("end", text)
        self.settlement_text.configure(state="disabled")

    def inspect_settlement_folder(self, folder=None):
        if folder is None:
            folder = filedialog.askdirectory(parent=self, title="Choose decoded No Man's Sky JSON folder",
                                             initialdir=self.settings.get("last_settlement_scan", self.settings["backup_dir"]))
        if not folder:
            return

        def work():
            from .nms_cloud import settlements
            return settlements.scan_folder(Path(folder)), settlements.render_text

        def done(result, error):
            if error:
                self.log(f"Settlement inspection failed: {error}", "error")
                messagebox.showerror("Settlement inspection failed", redact(error), parent=self)
                return
            report, render = result
            self.settlement_report = report
            self.settlement_folder = Path(folder)
            self.settings["last_settlement_scan"] = str(folder)
            save_settings(self.settings)
            self._set_settlement_text(render(report))
            diag_count = len(report.get("diagnostics", []))
            records = len(report.get("settlements", []))
            self.log(f"Settlement inspection complete: {report['files_scanned']} files, {records} record(s), "
                     f"{diag_count} diagnostic(s). No values changed.", "ok")
            messagebox.showinfo("Settlement inspection complete",
                                f"Scanned {report['files_scanned']} JSON file(s).\n"
                                f"Player identities found: {len(report.get('player_identities', []))}\n"
                                f"Settlement records found: {records}\n"
                                f"Diagnostics: {diag_count}\n\nNo save values were changed.", parent=self)
            self._refresh_dashboard()

        self._run_task(work, done, "Inspecting settlement records\u2026")

    def repair_settlement_owner(self):
        if not self.settlement_folder or not self.settlement_folder.is_dir():
            messagebox.showinfo("Inspect first", "Run Inspect decoded save folder first, then select a file from it.", parent=self)
            return
        file_path = filedialog.askopenfilename(parent=self, title="Select decoded JSON file containing SettlementStatesV2",
                                               initialdir=str(self.settlement_folder),
                                               filetypes=[("JSON files", "*.json"), ("All files", "*.*")])
        if not file_path:
            return
        try:
            from .nms_cloud import settlements
            targets = settlements.inspect_targets(Path(file_path))
        except Exception as exc:
            messagebox.showerror("Cannot inspect file", redact(exc), parent=self)
            return
        candidates = targets["settlements"]
        if not candidates:
            messagebox.showwarning("No settlements found",
                                   "No SettlementStatesV2 array was found in this file. Choose the save JSON that contains it.", parent=self)
            return
        selectable = [c for c in candidates if c["owner_present"]]
        if not selectable:
            messagebox.showwarning("No editable Owner record",
                                   "SettlementStatesV2 records exist, but none contains an existing Owner object.\n\n"
                                   "XCSE will not create undocumented fields. This save needs deeper inspection or a "
                                   "version-specific rule. The save was not changed.", parent=self)
            return
        chosen = self._choose_settlement(selectable)
        if not chosen:
            return

        identities = targets["identities"]
        identity_source = "save"
        identity = None
        if identities:
            labels = [f"{settlements._identity_label(i)}   [{i.get('path', '')}]" for i in identities]
            result = self._choose_dialog(
                "Owner identity",
                f"Choose the player identity for {chosen['name'] or '(unnamed settlement)'}.\n"
                "Values come from CommonStateData.UsedDiscoveryOwnersV2 in this save.",
                labels, confirm_label="USE SELECTED IDENTITY",
                extra_buttons=[("ENTER VALUES MANUALLY\u2026", "manual")],
            )
            if result["extra"] == "manual":
                identity = self._ask_manual_identity(identities[0])
                identity_source = "manual"
            elif result["index"] is not None:
                identity = {k: identities[result["index"]].get(k) for k in ("LID", "UID", "USN", "PTK") if identities[result["index"]].get(k)}
            else:
                return
        else:
            messagebox.showwarning("No player identity found",
                                   "UsedDiscoveryOwnersV2 has no identity in this file, so XCSE cannot verify a match automatically.\n\n"
                                   "You can enter the owner values manually. Only structural checks will be possible, and the "
                                   "preview will say so.", parent=self)
            identity = self._ask_manual_identity({})
            identity_source = "manual"
        if not identity:
            return
        try:
            identity = settlements.normalize_identity(identity)
            preview = settlements.repair_preview(
                Path(file_path), chosen["list_path"], chosen["index"], identity,
                expected_sha256=targets["file_sha256"], identity_source=identity_source,
            )
        except settlements.SettlementError as exc:
            messagebox.showerror("Repair preview refused", str(exc), parent=self)
            self.log("Settlement repair refused: " + str(exc), "warn")
            return
        if not preview["changed"]:
            messagebox.showinfo("No change needed",
                                "The selected Owner already has these values. Nothing was written.\n\n"
                                f"Owner: {json.dumps(preview['before'], ensure_ascii=False)}", parent=self)
            return
        preview_text = self._format_settlement_preview(preview)
        if not self._confirm_preview("Settlement repair preview", preview_text, confirm_label="APPLY REPAIR"):
            self.log("Settlement repair cancelled at preview.", "warn")
            return
        occupied = any(str((preview.get("before") or {}).get(k) or "").strip() for k in ("LID", "UID", "USN"))
        if not messagebox.askyesno(
            "Confirm settlement ownership change",
            f"Update ONLY {preview['settlement']} at {preview['path']}?\n\n"
            f"Before: {json.dumps(preview['before'], ensure_ascii=False)}\n"
            f"After:  {json.dumps(preview['after'], ensure_ascii=False)}\n\n"
            + ("This overwrites existing owner data. " if occupied else "")
            + "A verified backup is created before writing. Continue?",
            parent=self, icon="warning",
        ):
            self.log("Settlement repair cancelled at confirmation.", "warn")
            return
        args = dict(update_timestamp=None, expected_sha256=targets["file_sha256"],
                    confirm_overwrite=True, confirmed=True, identity_source=identity_source)

        def work():
            return settlements.apply_repair(Path(file_path), chosen["list_path"], chosen["index"], identity, **args)

        def done(result, error):
            if error:
                self.log("Settlement repair failed: " + str(error), "error")
                messagebox.showerror("Settlement repair failed", redact(error), parent=self)
                return
            if self.settlement_folder and self.settlement_folder.is_dir():
                try:
                    new_report = settlements.scan_folder(Path(self.settlement_folder))
                    self.settlement_report = new_report
                    self._set_settlement_text(settlements.render_text(new_report))
                except Exception:
                    pass
            validation = result.get("post_validation", {})
            self.log(f"Settlement owner updated: {result['path']}; backup: {result['backup']}", "ok")
            messagebox.showinfo(
                "Repair written and verified",
                f"Updated {result['settlement']}.\n\n"
                f"Path: {result['path']}\n"
                f"Before: {json.dumps(result['before'], ensure_ascii=False)}\n"
                f"After:  {json.dumps(result['after'], ensure_ascii=False)}\n\n"
                f"Owner status after repair: {validation.get('owner_status_after', 'unknown')}\n"
                f"Only the selected Owner object changed: {validation.get('only_target_owner_changed', False)}\n"
                f"Backup: {result['backup']}\n\n"
                "Open the repaired JSON in Save Editor, save it back to your downloaded save file, then test in game "
                "before uploading to Xbox cloud.", parent=self)
            self._refresh_dashboard()

        self._run_task(work, done, "Writing verified settlement repair\u2026")

    def _format_settlement_preview(self, preview):
        lines = [
            "XCSE \u2014 SETTLEMENT REPAIR PREVIEW (nothing has been written yet)",
            "=" * 62,
            f"File: {preview['file']}",
            f"Record: {preview['settlement']}  ({preview['path']})",
            f"UniqueId: {preview['unique_id'] or '-'}   SeedValue: {preview['seed'] or '-'}",
            f"Identity source: {preview['identity_source']}",
            "",
            "BEFORE  " + json.dumps(preview["before"], ensure_ascii=False),
            "AFTER   " + json.dumps(preview["after"], ensure_ascii=False),
            "",
            "CHANGES",
        ]
        for change in preview["changes"]:
            lines.append(f"  {change['field']}: {change['before']!r}  ->  {change['after']!r}")
        if preview.get("unchanged"):
            lines.append("Unchanged existing fields: " + ", ".join(preview["unchanged"]))
        lines += ["", f"Owner status: {preview['owner_status_before']}  ->  {preview['owner_status_after']}",
                  f"Matches a player identity after repair: {preview['matches_player_after']}", ""]
        if preview["warnings"]:
            lines.append("WARNINGS")
            for warning in preview["warnings"]:
                lines.append("  \u2022 " + warning)
        lines += ["", "XCSE will create a timestamped backup, write atomically, and verify that only this Owner object changed."]
        return "\n".join(lines)

    def _ask_manual_identity(self, template):
        template = template or {}
        lid = simpledialog.askstring("Owner identity", "Enter your LID (local/player ID):",
                                     initialvalue=str(template.get("LID") or ""), parent=self)
        if lid is None:
            return None
        uid = simpledialog.askstring("Owner identity", "Enter your UID (online ID, often the same as LID):",
                                     initialvalue=str(template.get("UID") or lid), parent=self)
        if uid is None:
            return None
        usn = simpledialog.askstring("Owner identity", "Enter your in-game username:",
                                     initialvalue=str(template.get("USN") or ""), parent=self)
        if usn is None:
            return None
        platform = simpledialog.askstring("Platform", "Enter the platform code (for example XBX, XB, PS, PC or ST):",
                                          initialvalue=str(template.get("PTK") or "XB"), parent=self)
        if platform is None:
            return None
        return {"LID": lid, "UID": uid, "USN": usn, "PTK": platform}

    def _choose_settlement(self, candidates):
        win = tk.Toplevel(self)
        win.title("Choose a settlement record")
        win.configure(bg=BG)
        win.transient(self)
        win.geometry("900x480")
        tk.Label(win, text="SettlementStatesV2 records with an existing Owner object", bg=BG, fg=FG,
                 font=_font(13, True)).pack(anchor="w", padx=14, pady=(14, 2))
        tk.Label(win, text="Status shows whether the Owner matches a player identity in UsedDiscoveryOwnersV2.",
                 bg=BG, fg=MUTED, font=_font(9)).pack(anchor="w", padx=14, pady=(0, 8))
        frame = tk.Frame(win, bg=BG)
        frame.pack(fill="both", expand=True, padx=14, pady=4)
        cols = ("name", "status", "unique", "owner")
        tree = ttk.Treeview(frame, columns=cols, show="headings", selectmode="browse")
        for col, title, width in (("name", "Settlement", 190), ("status", "Owner status", 190),
                                  ("unique", "UniqueId", 160), ("owner", "Owner metadata", 320)):
            tree.heading(col, text=title)
            tree.column(col, width=width, anchor="w", stretch=(col == "owner"))
        sb = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=sb.set)
        tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        for i, c in enumerate(candidates):
            owner = c.get("owner") or {}
            owner_text = ", ".join(f"{k}={v}" for k, v in owner.items() if k in ("LID", "UID", "USN", "PTK")) or "(blank)"
            tree.insert("", "end", iid=str(i), values=(f"{c['index']}: {c['name'] or '(unnamed)'}", c["status"],
                                                       c["unique_id"] or "-", owner_text))
        if candidates:
            tree.selection_set("0")
            tree.focus("0")
        chosen = {"value": None}

        def ok():
            sel = tree.selection()
            if not sel:
                return
            chosen["value"] = candidates[int(sel[0])]
            win.destroy()

        btns = tk.Frame(win, bg=BG)
        btns.pack(fill="x", padx=14, pady=(6, 14))
        self._button(btns, "SELECT SETTLEMENT", ok, tone="gold").pack(side="left")
        self._button(btns, "CANCEL", win.destroy, tone="ghost").pack(side="right")
        tree.bind("<Double-1>", lambda _e: ok())
        win.bind("<Return>", lambda _e: ok())
        win.grab_set()
        self.wait_window(win)
        return chosen["value"]

    def compare_settlement_backup(self):
        backup = filedialog.askopenfilename(parent=self, title="Choose a settlement backup file (.xcse-settlement-backup)",
                                            initialdir=str(self.settlement_folder or self.settings["backup_dir"]),
                                            filetypes=[("Settlement backups", "*.xcse-settlement-backup*"), ("JSON files", "*.json"), ("All files", "*.*")])
        if not backup:
            return
        current = filedialog.askopenfilename(parent=self, title="Choose the current JSON file to compare",
                                             initialdir=str(Path(backup).parent),
                                             filetypes=[("JSON files", "*.json"), ("All files", "*.*")])
        if not current:
            return
        try:
            from .nms_cloud import settlements
            result = settlements.compare_with_backup(Path(backup), Path(current))
        except Exception as exc:
            messagebox.showerror("Comparison failed", redact(exc), parent=self)
            return
        if result["identical"]:
            body = "The backup and the current file contain the same data."
        else:
            lines = ["Differences between the backup (before) and the current file (after):", ""]
            for item in result["diff"]:
                lines.append(f"{item['path']}\n    before: {item['before']}\n    after:  {item['after']}")
            if result["truncated"]:
                lines.append("\u2026 diff limited to 200 items \u2026")
            body = "\n".join(lines)
        self.log("Settlement backup comparison: " + ("identical" if result["identical"] else f"{len(result['diff'])} difference(s)"),
                 "ok" if result["identical"] else "warn")
        self._set_settlement_text("XCSE \u2014 SETTLEMENT BACKUP COMPARISON\n" + "=" * 44 + "\n\n" + body)
        self._show_text_dialog("Compare settlement backup with current", body)

    def restore_settlement_backup(self):
        backup = filedialog.askopenfilename(parent=self, title="Choose a settlement backup to restore",
                                            initialdir=str(self.settlement_folder or self.settings["backup_dir"]),
                                            filetypes=[("Settlement backups", "*.xcse-settlement-backup*"), ("JSON files", "*.json"), ("All files", "*.*")])
        if not backup:
            return
        target = filedialog.askopenfilename(parent=self, title="Choose the JSON file to restore over",
                                            initialdir=str(Path(backup).parent),
                                            filetypes=[("JSON files", "*.json"), ("All files", "*.*")])
        if not target:
            return
        if not messagebox.askyesno("Restore settlement backup",
                                   f"Replace this file with the backup?\n\nBackup: {backup}\nTarget: {target}\n\n"
                                   "A copy of the current target is kept first. Continue?", parent=self, icon="warning"):
            return
        try:
            from .nms_cloud import settlements
            result = settlements.restore_from_backup(Path(backup), Path(target))
        except Exception as exc:
            messagebox.showerror("Restore failed", redact(exc), parent=self)
            return
        self.log(f"Settlement file restored from backup: {result['restored']} (previous copy: {result['previous_copy']})", "ok")
        messagebox.showinfo("Restored", f"Restored {result['restored']}.\nPrevious copy kept at: {result['previous_copy']}", parent=self)

    def save_settlement_report(self):
        if not self.settlement_report:
            messagebox.showinfo("No report", "Run Inspect decoded save folder first.", parent=self)
            return
        path = filedialog.asksaveasfilename(parent=self, title="Save settlement recovery report", defaultextension=".json",
                                            initialfile="XCSE_Settlement_Recovery_Report.json",
                                            filetypes=[("JSON report", "*.json"), ("Text report", "*.txt")])
        if not path:
            return
        try:
            from .nms_cloud import settlements
            if path.lower().endswith(".txt"):
                Path(path).write_text(settlements.render_text(self.settlement_report), encoding="utf-8")
            else:
                settlements.write_report(self.settlement_report, Path(path))
        except Exception as exc:
            messagebox.showerror("Report failed", redact(exc), parent=self)
            return
        self.log(f"Saved settlement recovery report: {path}", "ok")
        messagebox.showinfo("Report saved", path, parent=self)

    def open_settlement_folder(self):
        if not self.settlement_folder or not self.settlement_folder.is_dir():
            messagebox.showinfo("No folder", "Run an inspection first.", parent=self)
            return
        self._open_path(self.settlement_folder)

    # ------------------------------------------------------------------ #
    # Dialogs and shared helpers
    # ------------------------------------------------------------------ #
    def _choose_dialog(self, title, prompt, labels, *, confirm_label="SELECT", extra_buttons=()):
        win = tk.Toplevel(self)
        win.title(title)
        win.configure(bg=BG)
        win.transient(self)
        win.geometry("760x420")
        tk.Label(win, text=title, bg=BG, fg=FG, font=_font(13, True)).pack(anchor="w", padx=14, pady=(14, 2))
        tk.Label(win, text=prompt, bg=BG, fg=MUTED, font=_font(9), justify="left", wraplength=720).pack(anchor="w", padx=14, pady=(0, 8))
        box = tk.Listbox(win, bg=PANEL, fg=FG, selectbackground=GREEN_DARK, selectforeground=WHITE,
                         font=_mono(9), relief="flat", highlightthickness=1, highlightbackground=LINE,
                         activestyle="none")
        for label in labels:
            box.insert("end", "  " + label)
        box.pack(fill="both", expand=True, padx=14, pady=4)
        if labels:
            box.selection_set(0)
        result = {"index": None, "extra": None}

        def ok():
            sel = box.curselection()
            if not sel:
                return
            result["index"] = int(sel[0])
            win.destroy()

        def extra(key):
            def run():
                result["extra"] = key
                win.destroy()
            return run

        btns = tk.Frame(win, bg=BG)
        btns.pack(fill="x", padx=14, pady=(6, 14))
        self._button(btns, confirm_label, ok, primary=True).pack(side="left")
        for label, key in extra_buttons:
            self._button(btns, label, extra(key), tone="gold").pack(side="left", padx=8)
        self._button(btns, "CANCEL", win.destroy, tone="ghost").pack(side="right")
        box.bind("<Double-1>", lambda _e: ok())
        win.bind("<Return>", lambda _e: ok())
        win.grab_set()
        self.wait_window(win)
        return result

    def _confirm_preview(self, title, text, *, confirm_label="CONFIRM") -> bool:
        win = tk.Toplevel(self)
        win.title(title)
        win.configure(bg=BG)
        win.transient(self)
        win.geometry("980x640")
        tk.Label(win, text=title, bg=BG, fg=GOLD, font=_font(13, True)).pack(anchor="w", padx=14, pady=(14, 6))
        frame = tk.Frame(win, bg=BG)
        frame.pack(fill="both", expand=True, padx=14)
        box = tk.Text(frame, bg="#0a0f0c", fg="#e2f0e6", font=_mono(9), wrap="word", relief="flat",
                      highlightthickness=1, highlightbackground=LINE, padx=10, pady=8)
        sb = ttk.Scrollbar(frame, orient="vertical", command=box.yview)
        box.configure(yscrollcommand=sb.set)
        box.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        box.insert("1.0", text)
        box.configure(state="disabled")
        result = {"ok": False}

        def accept():
            result["ok"] = True
            win.destroy()

        btns = tk.Frame(win, bg=BG)
        btns.pack(fill="x", padx=14, pady=12)
        self._button(btns, confirm_label, accept, primary=True).pack(side="left")
        self._button(btns, "CANCEL", win.destroy, tone="ghost").pack(side="right")
        win.bind("<Escape>", lambda _e: win.destroy())
        win.grab_set()
        self.wait_window(win)
        return result["ok"]

    def _show_text_dialog(self, title, text, *, width=100, height=30):
        win = tk.Toplevel(self)
        win.title(title)
        win.configure(bg=BG)
        win.transient(self)
        win.geometry(f"{min(width, 130) * 8}x{min(height, 40) * 19}")
        tk.Label(win, text=title, bg=BG, fg=GOLD, font=_font(12, True)).pack(anchor="w", padx=14, pady=(14, 6))
        frame = tk.Frame(win, bg=BG)
        frame.pack(fill="both", expand=True, padx=14)
        box = tk.Text(frame, bg=PANEL, fg=FG, font=_mono(9), wrap="word", relief="flat",
                      highlightthickness=1, highlightbackground=LINE, padx=10, pady=8)
        sb = ttk.Scrollbar(frame, orient="vertical", command=box.yview)
        box.configure(yscrollcommand=sb.set)
        box.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        box.insert("1.0", text)
        box.configure(state="disabled")
        self._button(win, "CLOSE", win.destroy, tone="default").pack(pady=(8, 12))
        win.bind("<Escape>", lambda _e: win.destroy())
        win.grab_set()
        return win

    def show_about(self):
        win = tk.Toplevel(self)
        win.title(f"About {APP_SHORT_NAME}")
        win.configure(bg=BG)
        win.transient(self)
        win.geometry("620x520")
        win.resizable(False, False)
        logo = tk.Canvas(win, width=90, height=78, bg=BG, highlightthickness=0)
        logo.pack(pady=(18, 4))
        self._draw_glitch_logo(logo, 0)
        tk.Label(win, text=APP_NAME, bg=BG, fg=FG, font=_font(17, True)).pack()
        tk.Label(win, text=f"Version {APP_VERSION}", bg=BG, fg=GREEN, font=_font(12, True)).pack(pady=(4, 0))
        tk.Label(win, text=f"Publisher: {APP_PUBLISHER}", bg=BG, fg=GOLD, font=_font(10, True)).pack(pady=(8, 0))
        tk.Label(win, text=APP_COPYRIGHT, bg=BG, fg=GOLD, font=_font(10)).pack()
        tk.Label(win, text=APP_TAGLINE, bg=BG, fg=MUTED, font=_font(9)).pack(pady=(8, 6))
        about = (
            "Back up, inspect, edit and recover Xbox game saves.\n"
            "Save Library: local Xbox save discovery, SHA-256 backups, verification and safe restore.\n"
            "Save Editor: full graphical No Man's Sky and Schedule I save editor with raw JSON fallback, optional NMSE "
            "editor hand-off, built-in save decoder and encoder, validation, tree view, search and replace, undo/redo, "
            "comparison and backups. Starships: Tazmd NMS Corvette Optimizer ship file export/import "
            "(.nmscorv, .nmsship, .so).\n"
            "Schedule I saves: local SaveGame_1 to SaveGame_5 JSON files, built-in Money, Rank, Time, Game, Metadata "
            "and player-cash forms, plus All values and RAW JSON.\n"
            "Save Tools: inspect encoded saves, open Schedule I saves, validate JSON and scan decoded saves.\n"
            "Settlement Recovery: owner diagnostics and guarded, previewed Owner metadata repair.\n\n"
            "Xbox Cloud Sync is experimental. It uses the Xbox app's own signed-in account through the "
            "native broker and never bypasses Xbox authentication or conflict protection.\n\n"
            "The emblem is a custom glitch-style Xbox-inspired design drawn by XCSE. It is not a Microsoft "
            "logo and does not imply endorsement.\n\n"
            "nms_cloud is adapted from Save Garage by its contributors, including LotteWS's Xbox cloud work, "
            "under GPL-3.0. Save format documentation and field-name mapping data come from MBINCompiler "
            "(mapping.json, LGPL-3.0); see the bundled NOTICE and LGPL-3.0 files. NMSE is optional and is not "
            "bundled or redistributed; XCSE can detect, launch and exchange saves with an installed NMSE copy.\n"
            "Save structure references: MBINCompiler (mapping.json, GcSettlementState.cs, GcDiscoveryOwner.cs)."
        )
        tk.Label(win, text=about, bg=BG, fg=MUTED, font=_font(8), justify="left", wraplength=560).pack(padx=30, pady=(4, 10))
        self._button(win, "CLOSE", win.destroy, primary=True).pack(pady=(0, 16))
        win.bind("<Escape>", lambda _e: win.destroy())
        win.grab_set()

    def _open_path(self, target):
        try:
            if os.name == "nt":
                os.startfile(target)  # type: ignore[attr-defined]
            else:
                subprocess.Popen(["xdg-open", str(target)])
        except Exception as exc:
            messagebox.showerror("Open failed", redact(exc), parent=self)

    # ------------------------------------------------------------------ #
    # Tasks, logging, status
    # ------------------------------------------------------------------ #
    def _call_ui_sync(self, fn):
        done = threading.Event()
        box: dict = {}

        def run():
            try:
                box["value"] = fn()
            except Exception as exc:
                box["error"] = exc
            finally:
                done.set()

        self.after(0, run)
        done.wait()
        if "error" in box:
            raise box["error"]
        return box.get("value")

    def _begin_task(self, message: str):
        self._busy_count += 1
        try:
            self.progress.start(12)
        except tk.TclError:
            pass
        if message:
            self._set_status(message, CYAN)

    def _end_task(self):
        self._busy_count = max(0, self._busy_count - 1)
        if self._busy_count == 0:
            try:
                self.progress.stop()
            except tk.TclError:
                pass

    def _run_task(self, work, on_done=None, message: str | None = None):
        self._begin_task(message or "Working\u2026")

        def runner():
            try:
                result, error = work(), None
            except Exception as exc:
                result, error = None, exc

            def finish():
                self._end_task()
                if on_done is not None:
                    on_done(result, error)

            try:
                self.after(0, finish)
            except (RuntimeError, tk.TclError):
                pass

        threading.Thread(target=runner, daemon=True).start()

    def _set_status(self, text: str, color: str = GREEN):
        self.status.set(text[:180])
        try:
            self.status_dot.itemconfigure(self._dot, fill=color)
        except tk.TclError:
            pass

    def log(self, msg, kind: str = "info", write_file: bool = True):
        clean = redact(msg)
        if hasattr(self, "logbox"):
            try:
                self.logbox.configure(state="normal")
                self.logbox.insert("end", datetime.datetime.now().strftime("%H:%M:%S  ") + clean + "\n", kind)
                self.logbox.see("end")
                self.logbox.configure(state="disabled")
            except tk.TclError:
                pass
        colors = {"ok": GREEN, "warn": GOLD, "error": RED, "info": GREEN}
        self._set_status(clean, colors.get(kind, GREEN))
        if write_file:
            log_event(clean, name="xcse.gui")

    def _on_close(self):
        if self._editor_dirty and not messagebox.askyesno(
            "Unsaved changes", "The save editor has unsaved changes. Close XCSE and discard them?", parent=self
        ):
            return
        self._alive = False
        if self._anim_after is not None:
            try:
                self.after_cancel(self._anim_after)
            except tk.TclError:
                pass
        self.destroy()


def main():
    try:
        app = App()
    except Exception as exc:
        log_event(f"XCSE could not start the interface: {exc}", name="xcse.gui")
        raise
    app.mainloop()
