"""Tkinter window for global LeadFinder searches and reviewed outreach drafts."""
import csv
import html
import os
import webbrowser
from tkinter import simpledialog
from urllib.parse import urlsplit
import queue
import threading
import tkinter as tk
from contextlib import closing
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from global_search import CATEGORIES, COUNTRIES
from leadfinder_global import (
    approve, connect, csv_safe, list_leads, make_draft, parse_cities, save_search, write_leads_csv,
)
from branding import BACKGROUND, GOLD, INK, SURFACE, apply_theme, header, rounded_panel
from updater_v1 import show_update_dialog
from morpheus_search import scan as morpheus_scan, score_saved_row
from morpheus_mailer import check_transport_config, next_eligible_preview, send_one, delivery_history
from morpheus_secure_settings import load_settings, save_settings, delete_settings, SecureSettingsError
from morpheus_google_oauth import (connect_google, disconnect_google,
                                   has_connection, configured_google_sender)
from morpheus_autopilot import import_optin_csv, check_candidate_health
from website_outreach import (PAGES_REPO, contact_payload, publish_github_preview,
                              publish_preview, review_website, submit_contact)

DB_PATH = Path.home() / "leadfinder-global.sqlite3"


def is_web_url(url, *, https_only=False):
    try:
        parsed = urlsplit(url)
        valid_port = parsed.port is None or 0 < parsed.port <= 65535
        return bool(
            parsed.scheme in (("https",) if https_only else ("http", "https"))
            and parsed.hostname and parsed.username is None and parsed.password is None
            and valid_port and not any(ch.isspace() or ord(ch) < 32 or ch == "\\" for ch in url)
        )
    except ValueError:
        return False


class GlobalLeadWindow(tk.Toplevel):
    def __init__(self, parent):
        super().__init__(parent)
        self.title("MORPHEUS | Global Intelligence")
        apply_theme(self)
        self.geometry("1280x820")
        self.minsize(960, 720)
        self.events = queue.Queue()
        self.selected_id = None
        self.rows = {}
        self.active_search = None
        self.auto_email = tk.BooleanVar(value=False)
        self._sending_email = False
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)
        top_header = header(self, "MORPHEUS // SEARCH",
                            "GLOBAL INTELLIGENCE  /  OPEN DATA  /  CONTROLLED OUTREACH")
        top_header.grid(row=0, column=0, sticky="ew")
        # Dedicated fixed-position toolbar control; never clipped by crowded search actions.
        self.update_button = ttk.Button(
            top_header, text="⟳ CHECK FOR UPDATES", style="Accent.TButton",
            command=lambda: show_update_dialog(self)
        )
        self.update_button.place(relx=1.0, x=-16, y=22, anchor="ne")
        self.email_settings_button = ttk.Button(
            top_header, text="✉ EMAIL SETTINGS", command=self.open_email_settings
        )
        self.email_settings_button.place(relx=1.0, x=-225, y=22, anchor="ne")
        self.email_history_button = ttk.Button(
            top_header, text="✉ ISTORIJA PORUKA", command=self.show_delivery_history
        )
        self.email_history_button.place(relx=1.0, x=-427, y=22, anchor="ne")

        controls = ttk.Frame(self, padding=12)
        controls.grid(row=1, column=0, sticky="ew")
        filters = ttk.Frame(controls, padding=(0, 6, 0, 0))
        filters.pack(side="bottom", fill="x")
        actions = ttk.Frame(controls, padding=(0, 8, 0, 0))
        actions.pack(side="bottom", fill="x")
        ttk.Label(controls, text="Država (ISO)").pack(side="left")
        self.country = ttk.Combobox(controls, width=9, values=list(COUNTRIES), state="readonly")
        self.country.set("RS")
        self.country.pack(side="left", padx=6)
        ttk.Label(controls, text="Gradovi (zarez)").pack(side="left", padx=(8, 0))
        self.city = ttk.Entry(controls, width=21)
        self.city.insert(0, "Beograd")
        self.city.pack(side="left", padx=6)
        ttk.Label(controls, text="Delatnost").pack(side="left")
        self.category = ttk.Combobox(controls, width=17, values=list(CATEGORIES), state="readonly")
        self.category.set("stomatolog")
        self.category.pack(side="left", padx=6)
        ttk.Label(controls, text="Mode").pack(side="left", padx=(10, 0))
        self.scan_mode = ttk.Combobox(controls, width=9, state="readonly", values=("Normal", "Deep"))
        self.scan_mode.set("Normal")
        self.scan_mode.pack(side="left", padx=5)
        self.scan_button = ttk.Button(controls, text="INITIATE SCAN", style="Accent.TButton", command=self.start_scan)
        self.scan_button.pack(side="left", padx=6)
        self.prospects_only = tk.BooleanVar(value=True)
        ttk.Checkbutton(filters, text="Bez sajta u OSM-u", variable=self.prospects_only,
                        command=self.refresh).pack(side="left")
        self.contacts_only = tk.BooleanVar(value=False)
        ttk.Checkbutton(filters, text="Ima telefon ili e-mail", variable=self.contacts_only,
                        command=self.refresh).pack(side="left", padx=12)
        self.export_leads_button = ttk.Button(filters, text="Izvezi prikazane firme", command=self.export_leads)
        self.export_leads_button.pack(side="right")
        ttk.Button(actions, text="Sve sačuvane pretrage", command=self.show_saved).pack(side="left")
        ttk.Label(actions, text="OSM: ugašene firme se preskaču; aktivnost ostalih nije potvrđena",
                  style="Muted.TLabel").pack(side="left", padx=10)
        ttk.Button(actions, text="Izvezi ponude", command=self.export).pack(side="right")
        ttk.Button(actions, text="Uvezi dozvoljene kontakte", command=self.import_optins).pack(side="left", padx=5)
        ttk.Button(actions, text="AUTO CHECK", command=self.check_outreach).pack(side="left", padx=5)
        ttk.Checkbutton(actions, text="AUTO EMAIL (approved only)", variable=self.auto_email,
                        command=self.toggle_auto_email).pack(side="left", padx=10)
        ttk.Button(actions, text="Pošalji 1 odobrenu", command=lambda: self.dispatch_email(manual=True)).pack(side="left", padx=4)


        table_canvas, table_frame = rounded_panel(self, radius=18, padding=12)
        table_canvas.grid(row=2, column=0, sticky="nsew", padx=12, pady=(4, 6))
        table_frame.columnconfigure(0, weight=1)
        table_frame.rowconfigure(0, weight=1)
        names = ("Firma", "Score", "Država", "Grad", "Delatnost", "Kontakt", "Sajt u OSM", "Dozvola", "Ponuda")
        self.table = ttk.Treeview(table_frame, columns=names, show="headings", selectmode="browse", height=12)
        for name in names:
            self.table.heading(name, text=name)
            self.table.column(name, width=110, minwidth=75)
        self.table.column("Firma", width=175)
        self.table.column("Score", width=65, minwidth=58, anchor="center")
        self.table.column("Kontakt", width=195)
        self.table.column("Država", width=72, minwidth=65)
        self.table.grid(row=0, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(table_frame, orient="vertical", command=self.table.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        horizontal = ttk.Scrollbar(table_frame, orient="horizontal", command=self.table.xview)
        horizontal.grid(row=1, column=0, sticky="ew")
        self.table.configure(yscrollcommand=scrollbar.set, xscrollcommand=horizontal.set)
        self.vertical_scrollbar = scrollbar
        self.table.bind("<<TreeviewSelect>>", self.select)
        # Tk does not consistently forward mouse-wheel events through Canvas-backed
        # rounded panels; bind only the lead list and its own scrollbar.
        for widget in (self.table, scrollbar, table_canvas):
            widget.bind("<MouseWheel>", self._scroll_leads)
            widget.bind("<Button-4>", self._scroll_leads)
            widget.bind("<Button-5>", self._scroll_leads)

        # One-row lead action bar; extended offer editor opens only on demand.
        compact_canvas, compact = rounded_panel(self, radius=15, padding=7)
        compact_canvas.configure(height=55)
        compact_canvas.grid(row=3, column=0, sticky="ew", padx=12, pady=(0, 6))
        compact.columnconfigure(0, weight=1)
        editor = tk.Toplevel(self)
        editor.withdraw()
        editor.title("Morpheus // Ponuda za izabranu firmu")
        editor.geometry("910x430")
        editor.minsize(760, 390)
        editor.configure(bg=BACKGROUND)
        editor.protocol("WM_DELETE_WINDOW", editor.withdraw)
        editor.columnconfigure(1, weight=1)
        self.selected_label = tk.StringVar(value="Izaberi firmu iz tabele.")
        ttk.Label(compact, textvariable=self.selected_label, style="Muted.TLabel").grid(
            row=0, column=0, sticky="ew", padx=(2, 12))
        ttk.Button(compact, text="Ponuda / kontrole", style="Accent.TButton",
                   command=self.open_offer_editor).grid(row=0, column=1, sticky="e")
        ttk.Label(editor, textvariable=self.selected_label).grid(
            row=0, column=0, columnspan=4, sticky="w", padx=8, pady=8)
        ttk.Label(editor, text="Potpis").grid(row=1, column=0, sticky="w")
        self.sender = ttk.Entry(editor)
        self.sender.grid(row=1, column=1, sticky="ew", padx=8)
        self.sender.insert(0, "Moja web agencija")
        self.make_button = ttk.Button(editor, text="Napravi ponudu", command=self.make)
        self.make_button.grid(row=1, column=2, padx=4)
        self.preview_button = ttk.Button(editor, text="Prikaži ponudu", command=self.preview)
        self.preview_button.grid(row=1, column=3, padx=4)

        self.preview_text = tk.Text(editor, height=5, wrap="word", bg=SURFACE, fg=INK,
                                    selectbackground=GOLD, selectforeground=BACKGROUND,
                                    relief="flat", padx=10, pady=8, font=("Segoe UI", 10))
        self.preview_text.grid(row=2, column=0, columnspan=4, sticky="ew", pady=8)
        self.preview_text.configure(state="disabled")

        self.verified = tk.BooleanVar(value=False)
        self.permission_check = ttk.Checkbutton(
            editor, variable=self.verified,
            text="Potvrdio/la sam osnov za kontaktiranje ove firme (nije automatska provera)",
        )
        self.permission_check.grid(row=3, column=0, columnspan=2, sticky="w")
        self.permission_button = ttk.Button(editor, text="Sačuvaj proveru", command=self.save_permission)
        self.permission_button.grid(row=3, column=2, padx=4)
        self.approve_button = ttk.Button(editor, text="Odobri za izvoz", command=self.approve_selected)
        self.approve_button.grid(row=3, column=3, padx=4)
        self.optout_button = ttk.Button(editor, text="Ne kontaktirati", command=self.opt_out)
        self.optout_button.grid(row=4, column=3, pady=5)
        self.demo_button = ttk.Button(editor, text="Demo sajta / redizajn", command=self.website_preview)
        self.demo_button.grid(row=4, column=0, sticky="w")
        self.copy_button = ttk.Button(editor, text="Kopiraj za kontakt formu", command=self.copy_outreach)
        self.copy_button.grid(row=4, column=1, sticky="w", padx=8)
        self.form_button = ttk.Button(editor, text="Popuni kontakt formu", command=self.contact_form)
        self.form_button.grid(row=4, column=2, padx=4)

        self.offer_editor = editor
        self.results = tk.StringVar()
        ttk.Label(table_frame, textvariable=self.results, style="Muted.TLabel").grid(
            row=2, column=0, sticky="w", pady=(5, 0))
        self.status = tk.StringVar(value="Izaberi grad i delatnost za pretragu.")
        ttk.Label(self, textvariable=self.status, padding=12).grid(row=4, column=0, sticky="ew")
        self.refresh()

    def _scroll_leads(self, event):
        """Vertical scrolling over the leads list (Windows/macOS/X11)."""
        if getattr(event, "num", None) == 4:
            steps = -1
        elif getattr(event, "num", None) == 5:
            steps = 1
        else:
            delta = getattr(event, "delta", 0)
            if not delta:
                return
            steps = -max(1, abs(delta) // 120) if delta > 0 else max(1, abs(delta) // 120)
        self.table.yview_scroll(steps, "units")
        return "break"

    def open_email_settings(self):
        """Configure Google OAuth2 send-only connection or optional legacy SMTP."""
        dialog = tk.Toplevel(self)
        dialog.title("Morpheus // Email Settings")
        dialog.geometry("570x465")
        dialog.resizable(False, False)
        dialog.transient(self)
        dialog.configure(bg=BACKGROUND)
        dialog.columnconfigure(1, weight=1)
        fields = (
            ("SMTP host", "smtp.gmail.com"),
            ("Port (TLS)", "587"),
            ("Email / user", "neodesignserbia@gmail.com"),
            ("From email", "neodesignserbia@gmail.com"),
        )
        entries = []
        try:
            saved = load_settings()
        except SecureSettingsError as error:
            saved = None
            messagebox.showwarning("Email Settings", str(error), parent=dialog)
        values = (
            (saved[0], str(saved[1]), saved[2], saved[4])
            if saved else tuple(value for _, value in fields)
        )
        for i, ((label, _), value) in enumerate(zip(fields, values)):
            ttk.Label(dialog, text=label).grid(row=i, column=0, sticky="w", padx=16, pady=9)
            entry = ttk.Entry(dialog)
            entry.insert(0, value)
            entry.grid(row=i, column=1, sticky="ew", padx=(8, 16), pady=9)
            entries.append(entry)
        ttk.Label(dialog, text="App Password (samo SMTP)").grid(
            row=4, column=0, sticky="w", padx=16, pady=9)
        secret = ttk.Entry(dialog, show="*")
        secret.grid(row=4, column=1, sticky="ew", padx=(8, 16), pady=9)
        ttk.Label(
            dialog,
            text="Preporučeno: Google OAuth2 — bez App Password lozinke.\\n"
                 "SMTP lozinka je samo opciona, za stariji način povezivanja.",
            style="Muted.TLabel",
        ).grid(row=5, column=0, columnspan=2, sticky="w", padx=16, pady=9)

        def save():
            try:
                host, port, user, sender = (entry.get().strip() for entry in entries)
                save_settings(host, int(port), user, secret.get().replace(" ", ""), sender)
            except (ValueError, SecureSettingsError, RuntimeError) as error:
                messagebox.showerror("Email Settings", str(error), parent=dialog)
                return
            secret.delete(0, "end")
            messagebox.showinfo("Email Settings",
                                "SMTP podaci su bezbedno sačuvani za ovaj Windows nalog. "
                                "Koristi 'Pošalji 1 odobrenu' za probu.",
                                parent=dialog)
            dialog.destroy()

        def remove():
            if messagebox.askyesno("Email Settings", "Ukloniti sačuvanu SMTP lozinku?",
                                   parent=dialog):
                try:
                    delete_settings()
                except SecureSettingsError as error:
                    messagebox.showerror("Email Settings", str(error), parent=dialog)
                else:
                    dialog.destroy()

        def connect_oauth():
            path = filedialog.askopenfilename(
                title="Google Desktop OAuth Client JSON",
                filetypes=[("Google OAuth JSON", "*.json")], parent=dialog
            )
            if not path:
                return
            address = entries[2].get().strip()
            sender = entries[3].get().strip()
            if address.casefold() != sender.casefold():
                messagebox.showerror("Google OAuth2",
                                     "USER i FROM EMAIL moraju biti ista Gmail adresa.",
                                     parent=dialog)
                return
            google_button.configure(state="disabled")
            oauth_status.set("Otvoriće se Google prijava u browseru…")

            def worker():
                try:
                    connect_google(path, address)
                    ok, msg = True, "Google OAuth2 povezan. App Password nije potreban."
                except Exception:
                    ok, msg = False, ("Google prijava nije završena. Proveri Desktop OAuth "
                                      "JSON, Gmail API, test korisnike i Google prijavu.")
                def finish():
                    if not dialog.winfo_exists():
                        return
                    google_button.configure(state="normal")
                    oauth_status.set("Povezano: " + address if ok else "Nije povezano")
                    if ok:
                        messagebox.showinfo("Google OAuth2", msg, parent=dialog)
                    else:
                        messagebox.showerror("Google OAuth2", msg, parent=dialog)
                try:
                    self.after(0, finish)
                except RuntimeError:
                    pass

            threading.Thread(target=worker, daemon=True).start()

        def disconnect_oauth():
            if not messagebox.askyesno("Google OAuth2",
                                       "Ukloniti lokalnu Google OAuth konekciju?",
                                       parent=dialog):
                return
            try:
                disconnect_google()
            except Exception:
                messagebox.showerror("Google OAuth2", "Ne mogu da uklonim token.",
                                     parent=dialog)
            else:
                oauth_status.set("Nije povezano")

        oauth_status = tk.StringVar(value="Nije povezano")
        if has_connection():
            try:
                oauth_status.set("Povezano: " + configured_google_sender())
            except Exception:
                oauth_status.set("Konekcija zahteva ponovno povezivanje")
        google_button = ttk.Button(dialog, text="Poveži Google OAuth2",
                                   style="Accent.TButton", command=connect_oauth)
        google_button.grid(row=7, column=0, sticky="w", padx=16, pady=8)
        ttk.Label(dialog, textvariable=oauth_status, style="Muted.TLabel").grid(
            row=7, column=1, sticky="w", padx=8)
        ttk.Button(dialog, text="Isključi Google", command=disconnect_oauth).grid(
            row=8, column=0, sticky="w", padx=16, pady=4)

        footer = ttk.Frame(dialog, padding=12)
        footer.grid(row=6, column=0, columnspan=2, sticky="e")
        ttk.Button(footer, text="Ukloni podešavanja", command=remove).pack(side="left", padx=5)
        ttk.Button(footer, text="Sačuvaj", style="Accent.TButton", command=save).pack(side="left", padx=5)
        ttk.Button(footer, text="Zatvori", command=dialog.destroy).pack(side="left", padx=5)
        dialog.grab_set()

    def open_offer_editor(self):
        self.offer_editor.deiconify()
        self.offer_editor.lift()
        self.offer_editor.focus_set()

    def import_optins(self):
        path = filedialog.askopenfilename(
            parent=self, title="CSV sa dokumentovanim pristankom",
            filetypes=[("CSV", "*.csv")]
        )
        if not path:
            return
        if not messagebox.askyesno(
            "Potvrda prava na kontakt",
            "CSV mora sadržati email, consent_source i consent_at. "
            "Potvrđuješ da je svako odobrenje stvarno dokumentovano i da pokriva "
            "slanje ovakvih ponuda? Morpheus ne može sam dokazati pravni osnov.",
            parent=self,
        ):
            return
        try:
            with closing(self.db()) as db:
                report = import_optin_csv(db, path, self.sender.get())
        except Exception as error:
            messagebox.showerror("Uvoz nije uspeo", str(error), parent=self)
            return
        self.refresh()
        self.status.set(
            f"AUTO CHECK: Uvezeno {report['imported']} | "
            f"Pripremljeno {report['prepared']} | "
            f"Bez jedinstvenog poklapanja {report['unmatched']}."
        )

    def check_outreach(self):
        try:
            with closing(self.db()) as db:
                report = check_candidate_health(db)
        except Exception as error:
            messagebox.showerror("Provera kontakata", str(error), parent=self)
            return
        messagebox.showinfo(
            "Morpheus // AUTO CHECK",
            "\\n".join((
                f"Spremno za slanje: {report['ready']}",
                f"Bez dokumentovanog pristanka: {report['missing_consent']}",
                f"Neispravan email: {report['invalid_email']}",
                f"Ne kontaktirati: {report['opt_out']}",
                f"Već pokušano: {report['already_attempted']}",
                f"Ostali statusi: {report['other']}",
                "Provera je tehnička; ne utvrđuje da firma nema sajt ili da je kontaktiranje zakonito."
            )),
            parent=self,
        )

    def show_delivery_history(self):
        """Show exact stored message text and Gmail provider acknowledgement."""
        with closing(self.db()) as db:
            entries = delivery_history(db)
        dialog = tk.Toplevel(self)
        dialog.title("Morpheus // Istorija poruka")
        dialog.geometry("900x610")
        dialog.minsize(650, 400)
        dialog.transient(self)
        dialog.columnconfigure(0, weight=1)
        dialog.rowconfigure(1, weight=1)
        ttk.Label(dialog, text="Gmail API prihvaćeno ≠ isporučeno u inbox.",
                  style="Muted.TLabel", padding=10).grid(row=0, column=0, sticky="ew")
        table_frame = ttk.Frame(dialog)
        table_frame.grid(row=1, column=0, sticky="nsew", padx=10)
        table_frame.rowconfigure(0, weight=1)
        table_frame.columnconfigure(0, weight=1)
        names = ("Datum (UTC)", "Primalac", "Status", "Naslov")
        table = ttk.Treeview(table_frame, columns=names, show="headings", height=10)
        for key, width in zip(names, (170, 230, 140, 270)):
            table.heading(key, text=key)
            table.column(key, width=width)
        table.grid(row=0, column=0, sticky="nsew")
        sb = ttk.Scrollbar(table_frame, orient="vertical", command=table.yview)
        sb.grid(row=0, column=1, sticky="ns")
        table.configure(yscrollcommand=sb.set)
        for i, item in enumerate(entries):
            recipient, subject, body, state, attempted, sent, detail, mid = item
            status = {"sent": "PRIHVAĆENO", "sending": "U TOKU",
                      "needs_review": "PROVERITI"}.get(state, state)
            table.insert("", "end", iid=str(i), values=(attempted, recipient, status, subject))
        meta = tk.StringVar(value="Izaberi poruku da vidiš tekst i potvrdu.")
        ttk.Label(dialog, textvariable=meta, padding=8).grid(row=2, column=0, sticky="ew")
        body_view = tk.Text(dialog, height=11, wrap="word", bg=SURFACE, fg=INK,
                            relief="flat", padx=10, pady=10)
        body_view.grid(row=3, column=0, sticky="nsew", padx=10, pady=5)
        dialog.rowconfigure(3, weight=1)
        body_view.configure(state="disabled")

        def select(event=None):
            selection = table.selection()
            if not selection:
                return
            recipient, subject, body, state, attempted, sent, detail, mid = entries[int(selection[0])]
            meta.set(
                f"Primalac: {recipient} | Pokušaj UTC: {attempted} | "
                f"Prihvaćeno UTC: {sent or 'nije potvrđeno'} | "
                f"Gmail Message ID: {mid or 'nema'} | {detail}"
            )
            body_view.configure(state="normal")
            body_view.delete("1.0", "end")
            body_view.insert("1.0", f"Naslov: {subject}\\n\\n{body or '[Nije sačuvan tekst pre ove verzije]'}")
            body_view.configure(state="disabled")

        table.bind("<<TreeviewSelect>>", select)
        if entries:
            table.selection_set("0")
            select()

    def toggle_auto_email(self):
        if self.auto_email.get():
            try:
                check_transport_config()
                with closing(self.db()) as db:
                    candidate, reason = next_eligible_preview(db)
            except Exception as error:
                self.auto_email.set(False)
                messagebox.showerror("SMTP podešavanja", str(error), parent=self)
                return
            description = (
                f"Prvi primalac: {candidate['recipient']}\\n"
                f"Naslov: {candidate['subject']}\\n"
                if candidate else "Trenutno nema odobrenih poruka.\\n"
            )
            if not messagebox.askyesno(
                "Uključi automatsko slanje",
                description + "\\nMorpheus će, dok je ovaj prozor otvoren, "
                "slati SAMO pojedinačno odobrene poruke. "
                "Najviše 10 pokušaja dnevno i minimalno 60 sekundi između pokušaja. "
                "Nema automatskog odobravanja kontakata. Uključiti?",
                parent=self,
            ):
                self.auto_email.set(False)
                return
            self.status.set("AUTO EMAIL ON — samo odobreni kontakti, aplikacija mora ostati otvorena.")
            self.dispatch_email()
        else:
            self.status.set("AUTO EMAIL OFF — nova slanja su zaustavljena.")

    def dispatch_email(self, manual=False):
        if self._sending_email:
            return
        try:
            check_transport_config()
        except Exception as error:
            self.auto_email.set(False)
            messagebox.showerror("SMTP nije podešen", str(error), parent=self)
            return
        if manual:
            with closing(self.db()) as db:
                preview, reason = next_eligible_preview(db)
            if not preview:
                messagebox.showinfo("Provera poruke", reason, parent=self)
                return
            message = (
                "Primalac: " + preview["recipient"] + "\\n"
                "Naslov: " + preview["subject"] + "\\n\\n"
                "TEKST PORUKE:\\n" + preview["body"] + "\\n\\n"
                "Pošalji ovu odobrenu poruku?"
            )
            if not messagebox.askyesno("Pregled pre slanja", message, parent=self):
                return
        self._manual_email = bool(manual)
        self._sending_email = True
        threading.Thread(target=self._email_worker, daemon=True).start()

    def _email_worker(self):
        try:
            sent, note = send_one(DB_PATH)
        except Exception as error:
            sent, note = False, "Automatsko slanje nije uspelo: " + str(error)
        try:
            self.after(0, self._email_complete, sent, note)
        except RuntimeError:
            pass

    def _email_complete(self, sent, note):
        self._sending_email = False
        self.status.set(note)
        self.refresh()
        if getattr(self, "_manual_email", False):
            messagebox.showinfo("Rezultat slanja" if sent else "Provera slanja",
                                note + "\\nDetalji i tekst: ISTORIJA PORUKA.", parent=self)
        self._manual_email = False
        if self.auto_email.get():
            # One message per cycle; never run an uncontrolled campaign.
            self.after(75000 if sent else 300000, self._auto_email_tick)

    def _auto_email_tick(self):
        if self.auto_email.get() and self.winfo_exists():
            self.dispatch_email()

    def db(self):
        return connect(str(DB_PATH))

    def show_saved(self):
        self.active_search = None
        self.refresh()

    def refresh(self):
        with closing(self.db()) as db:
            rows = list_leads(db, search=self.active_search, prospects_only=self.prospects_only.get(),
                              contacts_only=self.contacts_only.get())
        scope = "Sve sačuvane pretrage"
        if self.active_search is not None:
            country, cities, category = self.active_search
            places = ", ".join(cities) if len(cities) <= 2 else f"{len(cities)} gradova"
            scope = f"{country} · {places} · {category}"
        self.results.set(f"{scope}  |  Prikazano firmi: {len(rows)}")
        self.export_leads_button.configure(state="normal" if rows else "disabled")
        rows.sort(key=lambda row: (-score_saved_row(row)[0], row[1].casefold()))
        self.rows = {row[0]: row for row in rows}
        self.table.delete(*self.table.get_children())
        for row in rows:
            osm_id, name, country, city, category, email, site, permission, blocked, draft, phone, _, _ = row
            self.table.insert("", "end", iid=osm_id,
                              values=(name, score_saved_row(row)[0], country, city, category, email or phone or "—",
                                      "Nije naveden" if site == "not_listed_in_osm" else "Naveden",
                                      "Blokiran" if blocked else permission, draft))
        if self.selected_id in self.rows:
            self.table.selection_set(self.selected_id)
            self.table.see(self.selected_id)
        self.select()

    def select(self, event=None):
        selection = self.table.selection()
        self.selected_id = selection[0] if selection else None
        row = self.rows.get(self.selected_id)
        self.selected_label.set(
            " · ".join(value for value in (row[1], row[2], row[3], row[5], row[10]) if value)
            if row else "Izaberi firmu iz tabele."
        )
        self.verified.set(bool(row and row[7] == "verified"))
        enabled = "normal" if row and not row[8] else "disabled"
        for button in (self.preview_button, self.permission_button, self.approve_button, self.demo_button):
            button.configure(state=enabled)
        self.make_button.configure(state=enabled if row and row[6] == "not_listed_in_osm" else "disabled")
        self.optout_button.configure(state="normal" if row else "disabled")
        can_copy = row and not row[8] and row[7] == "verified" and row[9] in ("draft", "approved")
        for button in (self.copy_button, self.form_button):
            button.configure(state="normal" if can_copy else "disabled")
        self.show_text("")

    def show_text(self, value):
        self.preview_text.configure(state="normal")
        self.preview_text.delete("1.0", "end")
        self.preview_text.insert("1.0", value)
        self.preview_text.configure(state="disabled")

    def start_scan(self):
        country, category = self.country.get(), self.category.get()
        try:
            cities = parse_cities(self.city.get(), category)
        except ValueError as error:
            messagebox.showwarning("Gradovi", str(error), parent=self)
            return
        self.scan_button.configure(state="disabled")
        self.status.set(f"Pripremam pretragu za {len(cities)} gradova…")
        mode = self.scan_mode.get().lower()
        threading.Thread(target=self.scan_worker, args=(country, cities, category, mode), daemon=True).start()
        self.after(150, self.poll)

    def scan_worker(self, country, cities, category, mode="normal"):
        completed, failures = [], []
        for index, city in enumerate(cities, start=1):
            self.events.put(("progress", f"[{mode.upper()}] SCANNING {index}/{len(cities)} · {city}", None))
            try:
                with closing(self.db()) as db:
                    if mode == "deep":
                        save_search(db, country, city, category,
                                    scanner=lambda c, ci, ca: morpheus_scan(c, ci, ca, mode="deep"))
                    else:
                        save_search(db, country, city, category)
            except Exception as error:
                failures.append(f"{city}: {error}")
            else:
                completed.append(city)
        self.events.put(("done", (country, tuple(completed), category), failures))

    def poll(self):
        try:
            while True:
                kind, detail, failures = self.events.get_nowait()
                if kind == "done":
                    break
                self.status.set(detail)
        except queue.Empty:
            self.after(150, self.poll)
            return
        self.scan_button.configure(state="normal")
        _, completed, _ = detail
        if completed:
            self.active_search = detail
            self.refresh()
        self.status.set(f"Pretraženo gradova: {len(completed)} · Greške: {len(failures)}. "
                        "Isključene firme sa OSM oznakom zatvaranja; aktivnost ostalih treba proveriti.")
        if failures:
            messagebox.showwarning("Pretraga po gradovima", "\n\n".join(failures), parent=self)

    def make(self):
        if not self.selected_id:
            return
        try:
            with closing(self.db()) as db:
                make_draft(db, self.selected_id, self.sender.get())
        except ValueError as error:
            messagebox.showerror("Ponuda", str(error))
            return
        self.refresh()
        self.preview()
        self.status.set("Ponuda pripremljena. Email nije poslat.")

    def copy_outreach(self):
        with closing(self.db()) as db:
            draft = db.execute("""
                SELECT d.subject, d.body FROM outreach_drafts d
                JOIN global_leads l USING (osm_id)
                WHERE d.osm_id=? AND l.do_not_contact=0
                  AND l.contact_permission='verified' AND d.status IN ('draft', 'approved')
            """, (self.selected_id,)).fetchone()
        if draft:
            self.clipboard_clear()
            self.clipboard_append("\n\n".join(draft))
            self.status.set("Ponuda je kopirana za ručni unos u kontakt formu.")

    def network_task(self, label, action, *args):
        result = queue.Queue()
        dialog = tk.Toplevel(self)
        dialog.title(label)
        dialog.transient(self)
        dialog.protocol("WM_DELETE_WINDOW", lambda: None)
        ttk.Label(dialog, text=label + "…", padding=24).pack()
        dialog.grab_set()

        def run():
            try:
                result.put((True, action(*args)))
            except Exception as error:
                result.put((False, error))

        def check():
            if result.empty():
                dialog.after(100, check)
            else:
                dialog.destroy()

        threading.Thread(target=run, daemon=True).start()
        dialog.after(100, check)
        self.wait_window(dialog)
        success, value = result.get()
        if not success:
            messagebox.showerror(label, str(value), parent=self)
            return None
        return value

    def contact_form(self):
        lead_id = self.selected_id
        with closing(self.db()) as db:
            draft = db.execute("""
                SELECT l.website, d.subject, d.body FROM outreach_drafts d
                JOIN global_leads l USING (osm_id)
                WHERE d.osm_id=? AND l.do_not_contact=0
                  AND l.contact_permission='verified' AND d.status IN ('draft', 'approved')
            """, (lead_id,)).fetchone()
        if not draft:
            return
        website, subject, body = draft
        url = simpledialog.askstring(
            "Kontakt forma", "Unesi HTTPS adresu kontakt stranice firme.",
            initialvalue=website, parent=self,
        )
        if not url:
            return
        email = simpledialog.askstring("Pošiljalac", "Tvoja adresa za odgovor.", parent=self)
        sender = self.sender.get().strip()
        if not email or not sender:
            return
        email = email.strip()
        if email.count("@") != 1 or any(not part for part in email.split("@")) or any(c.isspace() for c in email):
            messagebox.showerror("Pošiljalac", "Unesi ispravnu adresu za odgovor.", parent=self)
            return
        result = self.network_task("Učitavanje kontakt forme", contact_payload, url.strip(), sender, email, subject, body)
        if result is None:
            return
        target, fields = result
        if not messagebox.askyesno(
            "Potvrdi slanje jedne poruke",
            f"Odredište: {target}\nPošiljalac: {sender} <{email}>\n\n{subject}\n\n{body}",
            parent=self,
        ):
            return
        with closing(self.db()) as db:
            current = db.execute("""
                SELECT d.subject, d.body FROM outreach_drafts d JOIN global_leads l USING (osm_id)
                WHERE d.osm_id=? AND l.do_not_contact=0 AND l.contact_permission='verified'
                  AND d.status IN ('draft', 'approved')
            """, (lead_id,)).fetchone()
        if current != (subject, body):
            self.status.set("Ponuda ili status firme je promenjen. Ponovo pregledaj poruku.")
            return
        status = self.network_task("Slanje kontakt forme", submit_contact, target, fields)
        if status is not None:
            self.status.set(f"Kontakt forma je odgovorila HTTP {status}. Proveri prijem kod firme.")

    def publish_demo(self, page):
        token = os.getenv("LEADFINDER_GITHUB_PAGES_TOKEN", "").strip()
        if token:
            if not messagebox.askyesno(
                "Objavi javni demo", f"Objaviti nezvanični demo u javnom repozitorijumu {PAGES_REPO}?",
                parent=self,
            ):
                return None
            return self.network_task("Objavljivanje na GitHub Pages", publish_github_preview, page, token)
        put_base = os.getenv("LEADFINDER_PREVIEW_WEBDAV_URL", "").strip()
        public_base = os.getenv("LEADFINDER_PREVIEW_PUBLIC_URL", "").strip()
        if not put_base or not public_base:
            return None
        if not messagebox.askyesno(
            "Objavi demo", f"Objaviti nezvanični demo na {public_base}?", parent=self,
        ):
            return None
        return self.network_task(
            "Objavljivanje demo stranice", publish_preview, page, put_base, public_base,
            os.getenv("LEADFINDER_PREVIEW_AUTHORIZATION", ""),
        )

    def website_preview(self):
        if not self.selected_id:
            return
        with closing(self.db()) as db:
            lead = db.execute("SELECT name,city,category,address,phone,website,language,do_not_contact FROM global_leads WHERE osm_id=?", (self.selected_id,)).fetchone()
        if not lead or lead[7]:
            return
        name, city, category, address, phone, website, language, _ = lead
        current_url = simpledialog.askstring(
            "Postojeći sajt", "Potvrdi ili unesi URL postojećeg sajta. Ostavi prazno za koncept novog sajta.",
            initialvalue=website, parent=self,
        )
        if current_url is None:
            return
        current_url = current_url.strip()
        if current_url and not is_web_url(current_url):
            messagebox.showerror("Postojeći sajt", "Unesi pun HTTP ili HTTPS URL.", parent=self)
            return
        suggestion = self.network_task("Procena postojećeg sajta", review_website, current_url, language == "sr") if current_url else None
        improvement = simpledialog.askstring(
            "Predlog za firmu", "Proveri predlog poboljšanja i prilagodi ga firmi.",
            initialvalue=suggestion or "", parent=self,
        )
        if improvement is None:
            return
        improvement = improvement.strip()
        path = filedialog.asksaveasfilename(parent=self, defaultextension=".html", initialfile="website-preview.html", filetypes=[("HTML", "*.html")])
        if not path:
            return
        e = html.escape
        sr = language == "sr"
        if current_url:
            title = "Predlog redizajna sajta" if sr else "Website redesign concept"
        else:
            title = "Predlog novog sajta" if sr else "Website design concept"
        original_label = "Postojeći sajt" if sr else "Current website"
        original_link = (
            f'<p><a style="color:inherit" href="{e(current_url)}" rel="noreferrer">{original_label}</a></p>'
            if current_url else ""
        )
        notice = "Nezvanični demonstracioni dizajn — nije aktivan sajt firme." if sr else "Unofficial design preview — not the business's live website."
        contact = "Kontakt" if sr else "Contact"
        location = "Lokacija" if sr else "Location"
        page = f"""<!doctype html><html lang="{'sr' if sr else 'en'}"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow"><title>{e(name)} | {title}</title><style>
        *{{box-sizing:border-box}}body{{margin:0;background:#f4f5f2;color:#172b2a;font:18px system-ui,sans-serif}}header,main,footer{{padding:clamp(24px,6vw,90px)}}header{{padding-block:20px;background:#fff;font-size:14px}}main{{background:#173c39;color:white;min-height:48vh}}h1{{font-size:clamp(40px,8vw,100px);line-height:1.05;margin:24px 0;overflow-wrap:anywhere}}section{{padding:40px clamp(24px,6vw,90px);display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:20px}}article{{background:white;padding:24px;border-radius:16px;overflow-wrap:anywhere}}footer{{font-size:14px}}</style><body><header>{e(notice)}</header><main><p>{e(city)} · {e(category)}</p><h1>{e(name)}</h1><p>{title}</p>{original_link}<p>{e(improvement)}</p></main><section><article><h2>{location}</h2><p>{e(address or city)}</p></article><article><h2>{contact}</h2><p>{e(phone or '—')}</p></article></section><footer>{e(notice)} · © OpenStreetMap contributors (business data)</footer></body></html>"""
        try:
            Path(path).write_text(page, encoding="utf-8")
        except OSError as error:
            messagebox.showerror("Preview", str(error), parent=self)
            return
        webbrowser.open(Path(path).resolve().as_uri())
        url = self.publish_demo(page) or simpledialog.askstring(
            "Preview link", "Unesi javni HTTPS link do demo sajta.", parent=self,
        )
        if not url:
            self.status.set("Lokalni HTML demo je sačuvan. Nije objavljen niti poslat.")
            return
        url = url.strip()
        if not is_web_url(url, https_only=True) or not self.sender.get().strip():
            messagebox.showerror("Preview", "Potreban je HTTPS link i potpis.", parent=self)
            return
        sender = self.sender.get().strip()
        subject = f"Predlog sajta za {name}" if sr else f"Website concept for {name}"
        body = (f"Poštovani,\n\nPripremio sam nezvanični koncept sajta za {name}: {url}\n\nAko vam je zanimljiv, možemo razgovarati o izradi.\n\n{sender}\n\nZa prekid kontakta odgovorite Odjava." if sr else f"Hello,\n\nI prepared an unofficial website design concept for {name}: {url}\n\nIf useful, we can discuss developing it further.\n\n{sender}\n\nReply Unsubscribe if you prefer no further contact.")
        if improvement:
            body = body.replace(f"\n\n{sender}\n\n", f"\n\n{improvement}\n\n{sender}\n\n", 1)
        from leadfinder_global import now
        with closing(self.db()) as db, db:
            db.execute("""INSERT INTO outreach_drafts(osm_id,subject,body,status,updated_at)
                SELECT osm_id,?,?,'draft',? FROM global_leads WHERE osm_id=? AND do_not_contact=0
                ON CONFLICT(osm_id) DO UPDATE SET subject=excluded.subject,body=excluded.body,status='draft',updated_at=excluded.updated_at""", (subject, body, now(), self.selected_id))
        self.refresh()
        self.preview()
        self.status.set("Preview ponuda pripremljena za ručno odobravanje.")

    def preview(self):
        if not self.selected_id:
            return
        with closing(self.db()) as db:
            row = db.execute(
                "SELECT subject,body,status FROM outreach_drafts WHERE osm_id=?",
                (self.selected_id,),
            ).fetchone()
        self.show_text(f"Naslov: {row[0]}\nStatus: {row[2]}\n\n{row[1]}" if row else "Ponuda još nije kreirana.")

    def save_permission(self):
        if not self.selected_id:
            return
        if not self.verified.get():
            messagebox.showinfo("Provera", "Potvrdi proveru pre označavanja dozvole.")
            return
        if not messagebox.askyesno("Potvrda", "Da li si samostalno proverio/la pravni osnov za kontaktiranje ovog primaoca?"):
            return
        with closing(self.db()) as db, db:
            db.execute("UPDATE global_leads SET contact_permission='verified' WHERE osm_id=? AND do_not_contact=0",
                       (self.selected_id,))
        self.refresh()
        self.status.set("Ručna provera zabeležena. Nije izvršena automatska pravna validacija.")

    def approve_selected(self):
        if not self.selected_id:
            return
        try:
            with closing(self.db()) as db:
                approve(db, self.selected_id)
        except ValueError as error:
            messagebox.showerror("Odobrenje", str(error))
            return
        self.refresh()
        self.status.set("Ponuda je odobrena za izvoz, ali nije poslata.")

    def opt_out(self):
        if not self.selected_id:
            return
        with closing(self.db()) as db, db:
            db.execute("UPDATE global_leads SET do_not_contact=1 WHERE osm_id=?", (self.selected_id,))
            db.execute("UPDATE outreach_drafts SET status='blocked' WHERE osm_id=?", (self.selected_id,))
        self.refresh()
        self.status.set("Firma označena kao 'Ne kontaktirati'.")

    def export_leads(self):
        if not self.rows:
            return
        path = filedialog.asksaveasfilename(parent=self, defaultextension=".csv",
                                            initialfile="leadfinder-firme.csv", filetypes=[("CSV", "*.csv")])
        if not path:
            return
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as output:
                write_leads_csv(output, self.rows.values())
        except (OSError, UnicodeError) as error:
            messagebox.showerror("Izvoz firmi", str(error), parent=self)
            return
        self.status.set(f"Izvezeno firmi: {len(self.rows)}.")

    def export(self):
        path = filedialog.asksaveasfilename(defaultextension=".csv", initialfile="leadfinder-ponude.csv",
                                            filetypes=[("CSV", "*.csv")])
        if not path:
            return
        try:
            with closing(self.db()) as db, open(path, "w", newline="", encoding="utf-8-sig") as output:
                writer = csv.writer(output)
                writer.writerow(("Firma", "Email", "Naslov", "Poruka"))
                for row in db.execute("""
                    SELECT l.name,l.email,d.subject,d.body
                    FROM outreach_drafts d JOIN global_leads l USING(osm_id)
                    WHERE d.status='approved' AND l.do_not_contact=0
                          AND l.contact_permission='verified' AND l.email <> ''
                    ORDER BY l.name
                """):
                    writer.writerow([csv_safe(x) for x in row])
        except (OSError, ValueError) as error:
            messagebox.showerror("Izvoz", str(error))
            return
        self.status.set("Izvezene su samo odobrene ponude. Nijedna nije poslata.")



def open_global_window(parent):
    GlobalLeadWindow(parent)


if __name__ == "__main__":
    root = tk.Tk()
    root.withdraw()
    window = GlobalLeadWindow(root)
    window.protocol("WM_DELETE_WINDOW", root.destroy)
    root.mainloop()
