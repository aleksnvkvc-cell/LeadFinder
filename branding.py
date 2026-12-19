"""Morpheus cyber-terminal theme for the desktop application."""
from pathlib import Path
import sys
import tkinter as tk
from tkinter import ttk

BACKGROUND = "#050A08"
SURFACE = "#0B1912"
HEADER = "#020604"
BORDER = "#145A31"
GOLD = "#47F598"
INK = "#E5FFF1"
MUTED = "#7FC6A0"


def asset(name):
    # PyInstaller extracts --add-data assets to sys._MEIPASS.
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / "assets" / name


def apply_theme(window):
    window.configure(background=BACKGROUND)
    style = ttk.Style(window)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass
    style.configure(".", font=("Segoe UI", 10), background=BACKGROUND, foreground=INK,
                    bordercolor=BORDER, lightcolor=BACKGROUND, darkcolor=BACKGROUND,
                    focuscolor=GOLD, selectbackground=GOLD, selectforeground=BACKGROUND)
    style.configure("TLabelframe", borderwidth=1)
    style.configure("TLabelframe.Label", foreground=GOLD, font=("Segoe UI", 10, "bold"))
    style.configure("Muted.TLabel", foreground=MUTED)
    style.configure("Terminal.TLabel", foreground=GOLD, font=("Consolas", 10, "bold"))
    style.configure("TButton", padding=(12, 7), background=SURFACE, foreground=INK)
    style.map("TButton", background=[("disabled", BACKGROUND), ("active", "#363026")],
              foreground=[("disabled", "#A39A88")])
    style.configure("Accent.TButton", background=GOLD, foreground=BACKGROUND,
                    font=("Segoe UI", 10, "bold"))
    style.map("Accent.TButton",
              background=[("disabled", SURFACE), ("active", "#FFD376")],
              foreground=[("disabled", MUTED), ("active", BACKGROUND)])
    style.configure("Treeview", rowheight=32, background=SURFACE, fieldbackground=SURFACE,
                    foreground=INK, borderwidth=1)
    style.map("Treeview", background=[("selected", GOLD)], foreground=[("selected", BACKGROUND)])
    style.configure("Treeview.Heading", background=HEADER, foreground=GOLD,
                    font=("Segoe UI", 10, "bold"), relief="flat", padding=(8, 7))
    style.map("Treeview.Heading", background=[("active", SURFACE)])
    style.configure("TEntry", fieldbackground=SURFACE, insertcolor=INK, padding=6)
    style.configure("TCombobox", fieldbackground=SURFACE, arrowcolor=GOLD, padding=6)
    style.map("TCombobox", fieldbackground=[("readonly", SURFACE)],
              selectbackground=[("readonly", SURFACE)], selectforeground=[("readonly", INK)])
    style.map("TCheckbutton", background=[("active", BACKGROUND)],
              indicatorcolor=[("selected", GOLD), ("!selected", SURFACE)])
    style.configure("TScrollbar", background=SURFACE, troughcolor=BACKGROUND, arrowcolor=GOLD)
    window.option_add("*TCombobox*Listbox.background", SURFACE)
    window.option_add("*TCombobox*Listbox.foreground", INK)
    window.option_add("*TCombobox*Listbox.selectBackground", GOLD)
    window.option_add("*TCombobox*Listbox.selectForeground", BACKGROUND)
    try:
        icon = asset("morpheus.ico")
        if icon.is_file():
            window.iconbitmap(default=str(icon))
    except tk.TclError:
        pass


def header(parent, title, subtitle):
    frame = tk.Frame(parent, bg=HEADER, height=82)
    frame.grid_propagate(False)
    frame.columnconfigure(0, weight=1)
    tk.Label(frame, text=title, bg=HEADER, fg=GOLD,
             font=("Consolas", 21, "bold"), anchor="w").grid(
        row=0, column=0, sticky="ew", padx=18, pady=(11, 0))
    tk.Label(frame, text=subtitle, bg=HEADER, fg=MUTED,
             font=("Consolas", 10), anchor="w").grid(
        row=1, column=0, sticky="ew", padx=18)
    return frame
