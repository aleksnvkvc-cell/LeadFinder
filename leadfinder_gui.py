"""Windows interface for LeadFinder Srbija."""
import csv
import os
import queue
import sqlite3
import threading
import tkinter as tk
import webbrowser
from contextlib import closing
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from urllib.parse import urlencode

from leadfinder import CATEGORIES, FIELDS, csv_safe, scan
from branding import BACKGROUND, GOLD, INK, SURFACE, apply_theme, header
from updates import show_update_dialog

CATEGORIES["stolarija"] = ("craft", "carpenter")
SITE = ("Potrebna provera", "Ima sajt", "Nisam našao sajt")
CONTACT = ("Novi", "Kontaktiran", "Odgovorio", "Javiti se ponovo", "Zatvoreno")
DATA = Path(os.getenv("LOCALAPPDATA", Path.home())) / "LeadFinder"


def connect():
    return sqlite3.connect(DATA / "leadfinder.sqlite3")


def initialize():
    DATA.mkdir(parents=True, exist_ok=True)
    with closing(connect()) as db, db:
        columns = ", ".join(f"{field} TEXT NOT NULL" for field in FIELDS[1:])
        db.execute(f"CREATE TABLE IF NOT EXISTS leads (osm_id TEXT PRIMARY KEY, {columns})")
        db.execute("""CREATE TABLE IF NOT EXISTS followup (
            osm_id TEXT PRIMARY KEY, site TEXT NOT NULL, contact TEXT NOT NULL, notes TEXT NOT NULL
        )""")


def search(city, category, events):
    try:
        rows = list(scan(city, category))
        with closing(connect()) as db, db:
            for osm_id, row in rows:
                if row is None:
                    db.execute("UPDATE followup SET site = ? WHERE osm_id = ? AND site <> ?",
                               (SITE[1], osm_id, SITE[1]))
                    db.execute("""DELETE FROM leads WHERE osm_id = ?
                        AND NOT EXISTS (SELECT 1 FROM followup WHERE followup.osm_id = leads.osm_id)""",
                               (osm_id,))
                else:
                    db.execute("INSERT OR REPLACE INTO leads VALUES (?, ?, ?, ?, ?, ?, ?, ?)", row)
        count = sum(row is not None for _, row in rows)
        events.put((True, (f"{city} · {category} · {count} kandidata iz OpenStreetMap-a"
                          if count else f"{city} · {category}: nema firmi bez navedenog sajta u OSM podacima. Probaj drugu delatnost.")))
    except Exception as error:
        events.put((False, f"Pretraga nije uspela. {error}"))


class LeadFinder:
    def __init__(self, root):
        self.root = root
        self.events = queue.Queue()
        self.selected = None
        self.rows = {}
        root.title("LeadFinder AI | Srbija")
        apply_theme(root)
        root.geometry("1060x620")
        root.minsize(760, 500)
        root.columnconfigure(0, weight=1)
        root.rowconfigure(2, weight=1)
        header(root, 'LeadFinder AI', 'Pretraga firmi u Srbiji').grid(row=0, column=0, sticky='ew')
        toolbar = ttk.Frame(root, padding=12)
        toolbar.grid(row=1, column=0, sticky="ew")
        actions = ttk.Frame(toolbar, padding=(0, 8, 0, 0))
        actions.pack(side="bottom", fill="x")
        ttk.Label(toolbar, text="Grad ili opština").pack(side="left")
        self.city = ttk.Entry(toolbar, width=22)
        self.city.insert(0, "Beograd")
        self.city.pack(side="left", padx=(8, 16))
        ttk.Label(toolbar, text="Delatnost").pack(side="left")
        self.category = ttk.Combobox(toolbar, state="readonly", values=list(CATEGORIES), width=16)
        self.category.current(0)
        self.category.pack(side="left", padx=8)
        self.search_button = ttk.Button(toolbar, text="Pretraži", style="Accent.TButton", command=self.start_search)
        self.search_button.pack(side="left")
        ttk.Button(actions, text="Izvezi CSV", command=self.export).pack(side="right")
        ttk.Button(actions, text="Check for Updates", command=lambda: show_update_dialog(self.root)).pack(side="right", padx=5)
        ttk.Button(actions, text="Globalna pretraga", command=self.open_global).pack(side="right", padx=8)
        table = ttk.Frame(root, padding=(12, 0))
        table.grid(row=2, sticky="nsew")
        names = ("Firma", "Grad", "Delatnost", "Telefon", "Provera sajta", "Kontakt")
        self.table = ttk.Treeview(table, columns=names, show="headings", selectmode="browse")
        for name in names:
            self.table.heading(name, text=name)
            self.table.column(name, width=125, minwidth=75)
        scrollbar = ttk.Scrollbar(table, command=self.table.yview)
        self.table.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.table.pack(fill="both", expand=True)
        self.table.bind("<<TreeviewSelect>>", self.select)
        details = ttk.Frame(root, padding=12)
        details.grid(row=3, sticky="ew")
        details.columnconfigure(1, weight=1)
        self.info = tk.StringVar(value="Izaberi firmu iz tabele.")
        ttk.Label(details, textvariable=self.info).grid(columnspan=4, sticky="w", pady=(0, 8))
        ttk.Label(details, text="Provera sajta").grid(row=1, column=0, sticky="w")
        self.site = ttk.Combobox(details, values=SITE, state="readonly")
        self.site.grid(row=1, column=1, sticky="w", padx=8)
        ttk.Label(details, text="Kontakt").grid(row=1, column=2, sticky="w")
        self.contact = ttk.Combobox(details, values=CONTACT, state="readonly")
        self.contact.grid(row=1, column=3, sticky="w", padx=8)
        ttk.Label(details, text="Beleške").grid(row=2, column=0, sticky="nw", pady=8)
        self.notes = tk.Text(details, height=3, wrap="word", bg=SURFACE, fg=INK,
                             insertbackground=GOLD, selectbackground=GOLD, selectforeground=BACKGROUND,
                             relief="flat", padx=10, pady=6, font=("Segoe UI", 10))
        self.notes.grid(row=2, column=1, columnspan=3, sticky="ew", padx=8, pady=8)
        self.google = ttk.Button(details, text="Potraži sajt", command=self.open_search)
        self.google.grid(row=3, column=0, sticky="w")
        self.map_button = ttk.Button(details, text="Otvori mapu", command=self.open_map)
        self.map_button.grid(row=3, column=1, sticky="w", padx=8)
        self.save_button = ttk.Button(details, text="Sačuvaj", command=self.save)
        self.save_button.grid(row=3, column=3, sticky="e")
        self.status = tk.StringVar(value="Izvor podataka: © OpenStreetMap contributors, preko Overpass API-ja")
        ttk.Label(root, textvariable=self.status, padding=(12, 2, 12, 10)).grid(row=4, sticky="w")
        self.refresh()

    def refresh(self):
        with closing(connect()) as db:
            rows = db.execute("""SELECT leads.*, followup.site, followup.contact, followup.notes
                FROM leads LEFT JOIN followup USING (osm_id) ORDER BY city, name, osm_id""").fetchall()
        self.rows = {row[0]: row for row in rows}
        self.table.delete(*self.table.get_children())
        for osm_id, name, city, category, address, phone, email, url, site, contact, notes in rows:
            self.table.insert("", "end", iid=osm_id,
                              values=(name, city, category, phone, site or SITE[0], contact or CONTACT[0]))
        if self.selected in self.rows:
            self.table.selection_set(self.selected)
        self.select()

    def select(self, event=None):
        selection = self.table.selection()
        self.selected = selection[0] if selection else None
        row = self.rows.get(self.selected)
        self.notes.configure(state="normal")
        self.notes.delete("1.0", "end")
        if row:
            self.info.set(" · ".join(value for value in (row[1], row[4], row[5], row[6]) if value))
            self.site.set(row[8] or SITE[0])
            self.contact.set(row[9] or CONTACT[0])
            self.notes.insert("1.0", row[10] or "")
        else:
            self.info.set("Izaberi firmu iz tabele.")
            self.site.set("")
            self.contact.set("")
            self.notes.configure(state="disabled")
        state = "normal" if row else "disabled"
        for button in (self.google, self.map_button, self.save_button):
            button.configure(state=state)
        for selector in (self.site, self.contact):
            selector.configure(state="readonly" if row else "disabled")

    def start_search(self):
        city = self.city.get().strip()
        if not city:
            messagebox.showinfo("Grad ili opština", "Unesi naziv grada ili opštine.")
            return
        self.search_button.configure(state="disabled")
        self.status.set(f"Pretražujem {city} preko OpenStreetMap-a…")
        threading.Thread(target=search, args=(city, self.category.get(), self.events), daemon=True).start()
        self.root.after(120, self.check_search)

    def check_search(self):
        try:
            success, status = self.events.get_nowait()
        except queue.Empty:
            self.root.after(120, self.check_search)
            return
        self.search_button.configure(state="normal")
        self.status.set(status)
        if success:
            self.refresh()
        else:
            messagebox.showerror("Greška u pretrazi", status)

    def save(self):
        with closing(connect()) as db, db:
            db.execute("INSERT OR REPLACE INTO followup VALUES (?, ?, ?, ?)",
                       (self.selected, self.site.get(), self.contact.get(), self.notes.get("1.0", "end-1c")))
        self.refresh()
        self.status.set("Evidencija kontakta je sačuvana.")

    def open_global(self):
        from leadfinder_global_gui import open_global_window
        open_global_window(self.root)

    def open_search(self):
        row = self.rows[self.selected]
        webbrowser.open("https://www.google.com/search?" + urlencode({"q": f"{row[1]} {row[2]} sajt"}))

    def open_map(self):
        webbrowser.open(self.rows[self.selected][7])

    def export(self):
        path = filedialog.asksaveasfilename(defaultextension=".csv", initialfile="leadfinder.csv",
                                            filetypes=[("CSV", "*.csv")])
        if not path:
            return
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as output:
                writer = csv.writer(output)
                writer.writerow((*FIELDS, "site_status", "contact_status", "notes"))
                for row in self.rows.values():
                    writer.writerow([csv_safe(value or "") for value in row])
        except OSError as error:
            messagebox.showerror("Greška pri izvozu", str(error))
        else:
            self.status.set("CSV je sačuvan.")


if __name__ == "__main__":
    root = tk.Tk()
    try:
        initialize()
        LeadFinder(root)
    except (OSError, sqlite3.Error) as error:
        messagebox.showerror("LeadFinder Srbija", f"Podaci aplikacije nisu dostupni. {error}")
    else:
        root.mainloop()
