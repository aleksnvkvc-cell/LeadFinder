"""Check the newest successful Windows build for this private repository.

The program never stores a GitHub token or installs an update automatically.
When no token is available it opens the authenticated Actions page in a browser.
"""
import json
import os
import re
import webbrowser
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

REPOSITORY = "aleksnvkvc-cell/LeadFinder"
BRANCH = "main"
BUILDS_URL = f"https://github.com/{REPOSITORY}/actions/workflows/windows-exe.yml"
API_URL = (
    f"https://api.github.com/repos/{REPOSITORY}/actions/workflows/"
    f"windows-exe.yml/runs?branch={BRANCH.replace('/', '%2F')}&status=success&per_page=1"
)

try:
    from build_info import BUILD_SHA
except ImportError:
    BUILD_SHA = ""  # Developer run: not a packaged build.


def check_for_updates(token=None, current_sha=None, opener=urlopen):
    """Return a status and browser URL. Never expose credentials or download a binary.

    Status: authentication_needed, update_available, up_to_date, unknown, error.
    """
    token = (token if token is not None else os.environ.get("LEADFINDER_GITHUB_TOKEN", "")).strip()
    current_sha = BUILD_SHA if current_sha is None else current_sha
    if not token:
        return ("authentication_needed", BUILDS_URL,
                "Repozitorijum je privatan. Otvori GitHub Actions i prijavi se "
                "da proveriš najnoviji Windows EXE. Za direktnu proveru možeš "
                "postaviti LEADFINDER_GITHUB_TOKEN u Windows okruženje.")
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "LeadFinderAI/0.4",
        "Authorization": "Bearer " + token,
        "X-GitHub-Api-Version": "2022-11-28",
    }
    try:
        request = Request(API_URL, headers=headers)
        with opener(request, timeout=15) as response:
            payload = json.load(response)
        if not isinstance(payload, dict):
            raise ValueError("Invalid workflow response")
        runs = payload.get("workflow_runs", [])
        if not isinstance(runs, list) or (runs and not isinstance(runs[0], dict)):
            raise ValueError("Invalid workflow runs")
        if not runs:
            return ("unknown", BUILDS_URL, "Još nema uspešnih Windows verzija na GitHub-u.")
        run = runs[0]
        sha = run.get("head_sha", "")
        if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{40}", sha):
            return ("error", BUILDS_URL, "GitHub nije vratio ispravan identifikator verzije.")
        link = run.get("html_url", BUILDS_URL)
        if not isinstance(link, str) or not link.startswith(
            f"https://github.com/{REPOSITORY}/actions/runs/"
        ):
            link = BUILDS_URL
        if not current_sha or not re.fullmatch(r"[0-9a-f]{40}", current_sha):
            return ("unknown", link, "Ova instalacija nema ugrađen broj verzije; proveri ručno.")
        if sha == current_sha:
            return ("up_to_date", link, "Već koristiš najnoviji uspešno izgrađen Windows EXE.")
        return ("update_available", link, "Dostupna je druga, novija objavljena Windows verzija.")
    except HTTPError as error:
        if error.code in (401, 403, 404):
            return ("authentication_needed", BUILDS_URL,
                    "GitHub provera nije autorizovana. Proveri pristupni token i prava za privatni repozitorijum.")
        return ("error", BUILDS_URL, f"GitHub API greška HTTP {error.code}.")
    except (URLError, TimeoutError, ValueError, OSError, TypeError, KeyError):
        return ("error", BUILDS_URL, "Provera nije uspela. Proveri internet ili otvori GitHub Actions.")


def show_update_dialog(parent):
    """Run network check on a worker thread to keep Tkinter responsive."""
    import threading
    from tkinter import messagebox

    from queue import Empty, Queue

    results = Queue(maxsize=1)

    def present():
        try:
            status, link, message = results.get_nowait()
        except Empty:
            schedule()
            return
        parent.unbind("<Destroy>", binding)
        if status == "up_to_date":
            messagebox.showinfo("LeadFinder AI – Check for Updates", message, parent=parent)
        elif messagebox.askyesno("LeadFinder AI – Check for Updates",
                                 message + "\n\nOtvoriti GitHub u pregledaču?", parent=parent):
            webbrowser.open(link)

    # Associate the timer with the root and cancel it when this window closes.
    def poll():
        nonlocal timer
        timer = None
        present()

    def schedule():
        nonlocal timer
        timer = parent.after(100, poll)

    def cancel(event):
        if event.widget is parent and timer is not None:
            parent.after_cancel(timer)

    timer = None
    binding = parent.bind("<Destroy>", cancel, add="+")
    threading.Thread(target=lambda: results.put(check_for_updates()), daemon=True).start()
    schedule()
