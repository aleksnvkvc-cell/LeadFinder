"""Exercise both desktop windows with temporary databases on Windows."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


@unittest.skipUnless(sys.platform == "win32", "Windows desktop test")
class DesktopTests(unittest.TestCase):
    def test_search_windows_use_dark_theme_and_open_at_minimum_size(self):
        import tkinter as tk
        from tkinter import ttk

        import branding
        import leadfinder_global_gui as global_gui
        import leadfinder_gui as local_gui

        root = tk.Tk()
        self.addCleanup(root.destroy)
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            with patch.object(local_gui, "DATA", directory / "local"), \
                 patch.object(global_gui, "DB_PATH", directory / "global.sqlite3"):
                local_gui.initialize()
                local = local_gui.LeadFinder(root)
                local.open_global()
                window = next(child for child in root.winfo_children()
                              if isinstance(child, global_gui.GlobalLeadWindow))
                for screen in (root, window):
                    width, height = screen.minsize()
                    screen.geometry(f"{width}x{height}")
                root.update()
                self.assertEqual(root.cget("background"), branding.BACKGROUND)
                self.assertEqual(ttk.Style(root).lookup("Accent.TButton", "background"), branding.GOLD)
                self.assertGreater(local.search_button.winfo_width(), 1)
                self.assertGreater(window.scan_button.winfo_width(), 1)
                # Updater must remain on-screen even at the minimum window width.
                update = window.update_button
                self.assertTrue(update.winfo_ismapped())
                self.assertGreater(update.winfo_width(), 90)
                self.assertTrue(window.email_settings_button.winfo_ismapped())
                self.assertTrue(callable(window.show_delivery_history))
                self.assertGreater(window.email_settings_button.winfo_width(), 60)
                update_x = update.winfo_rootx() - window.winfo_rootx()
                self.assertGreaterEqual(update_x, 0)
                self.assertLessEqual(update_x + update.winfo_width(), window.winfo_width())
                self.assertGreaterEqual(window.table.winfo_height(), 64)
                # Wheel events must scroll the table, not an unrelated outer canvas.
                from types import SimpleNamespace
                with patch.object(window.table, "yview_scroll") as scroll:
                    self.assertEqual(
                        window._scroll_leads(SimpleNamespace(delta=-120, num=None)),
                        "break")
                    scroll.assert_called_once_with(1, "units")
                with patch.object(window.table, "yview_scroll") as scroll:
                    window._scroll_leads(SimpleNamespace(delta=0, num=4))
                    scroll.assert_called_once_with(-1, "units")
                self.assertTrue(window.vertical_scrollbar.winfo_ismapped())
                self.assertIn("stomatolog", local.category.cget("values"))
                self.assertEqual(window.category.get(), "stomatolog")
                self.assertTrue(window.prospects_only.get())
                self.assertGreater(window.export_leads_button.winfo_width(), 1)
                self.assertFalse(window.contacts_only.get())
                window.show_saved()
                self.assertIn("Prikazano firmi: 0", window.results.get())

                record = ("node/1", "Ordinacija", "RS", "Beograd", "stomatolog", "",
                          "+381 11 123456", "", "", "https://www.openstreetmap.org/node/1",
                          "sr", "not_listed_in_osm")
                with patch("leadfinder_global.scan", side_effect=[iter([record]), ValueError("Greška")]), \
                     patch.object(global_gui.messagebox, "showwarning") as warning:
                    window.scan_worker("RS", ("Beograd", "Novi Sad"), "stomatolog")
                    window.poll()
                    warning.assert_called_once()
                self.assertEqual(window.active_search, ("RS", ("Beograd",), "stomatolog"))
                self.assertEqual(window.table.get_children(), ("node/1",))
                output = directory / "firme.csv"
                with patch.object(global_gui.filedialog, "asksaveasfilename", return_value=str(output)):
                    window.export_leads_button.invoke()
                self.assertIn("Ordinacija", output.read_text(encoding="utf-8-sig"))
