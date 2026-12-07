"""Shared visual identity for the LeadFinder desktop interface."""
from pathlib import Path
import sys
import tkinter as tk
from tkinter import ttk

NAVY = "#071B3D"
BLUE = "#0D3673"
GOLD = "#E9B949"
PALE = "#EDF3FA"
WHITE = "#FFFFFF"
INK = "#102B54"


def asset(name):
    # PyInstaller extracts --add-data assets to sys._MEIPASS.
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / "assets" / name


def apply_theme(window):
    window.configure(background=PALE)
    style = ttk.Style(window)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass
    style.configure(".", font=("Segoe UI", 10), background=PALE, foreground=INK)
    style.configure("TFrame", background=PALE)
    style.configure("TLabelframe", background=PALE, foreground=NAVY, bordercolor="#CBD8EA")
    style.configure("TLabelframe.Label", background=PALE, foreground=BLUE, font=("Segoe UI", 10, "bold"))
    style.configure("TLabel", background=PALE, foreground=INK)
    style.configure("TButton", padding=(11, 7), background=BLUE, foreground=WHITE, borderwidth=0)
    style.map("TButton",
              background=[("disabled", "#A9B9CA"), ("active", "#1555A0")],
              foreground=[("disabled", "#3A4B60"), ("active", WHITE)])
    style.configure("Accent.TButton", background=GOLD, foreground=NAVY, font=("Segoe UI", 10, "bold"))
    style.map("Accent.TButton",
              background=[("disabled", "#C6D0DD"), ("active", "#FFCF6C")],
              foreground=[("disabled", "#3A4B60"), ("active", NAVY)])
    style.configure("Treeview", rowheight=29, background=WHITE, fieldbackground=WHITE,
                    foreground=INK, borderwidth=0)
    style.map("Treeview", background=[("selected", BLUE)], foreground=[("selected", WHITE)])
    style.configure("Treeview.Heading", background=NAVY, foreground=GOLD,
                    font=("Segoe UI", 10, "bold"), relief="flat", padding=(8, 8))
    style.map("Treeview.Heading", background=[("active", BLUE)])
    style.configure("TEntry", fieldbackground=WHITE, foreground=INK, padding=5)
    style.configure("TCombobox", fieldbackground=WHITE, foreground=INK, padding=5)
    style.configure("TCheckbutton", background=PALE, foreground=INK)
    try:
        icon = asset("leadfinder.ico")
        if icon.is_file():
            window.iconbitmap(default=str(icon))
    except tk.TclError:
        pass


def header(parent, title, subtitle):
    frame = tk.Frame(parent, bg=NAVY, height=82)
    frame.grid_propagate(False)
    frame.columnconfigure(0, weight=1)
    tk.Label(frame, text="LF  " + title, bg=NAVY, fg=GOLD,
             font=("Segoe UI", 19, "bold"), anchor="w").grid(
        row=0, column=0, sticky="ew", padx=18, pady=(11, 0))
    tk.Label(frame, text=subtitle, bg=NAVY, fg="#BFCFE5",
             font=("Segoe UI", 10), anchor="w").grid(
        row=1, column=0, sticky="ew", padx=18)
    return frame
