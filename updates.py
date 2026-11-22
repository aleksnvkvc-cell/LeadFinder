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
BRANCH = "feature/global-search-outreach"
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
        runs = payload.get("workflow_runs", [])
        if not runs:
            return ("unknown", BUILDS_URL, "Još nema uspešnih Windows verzija na GitHub-u.")
        run = runs[0]
        sha = run.get("head_sha", "")
        if not re.fullmatch(r"[0-9a-f]{40}", sha):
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

    def worker():
        result = check_for_updates()

        def present():
            status, link, message = result
            if status in ("update_available", "authentication_needed", "unknown", "error"):
                if messagebox.askyesno("LeadFinder AI – Check for Updates",
                                       message + "\n\nOtvoriti GitHub u pregledaču?", parent=parent):
                    webbrowser.open(link)
            else:
                messagebox.showinfo("LeadFinder AI – Check for Updates", message, parent=parent)
        try:
            parent.after(0, present)
        except RuntimeError:
            pass

    threading.Thread(target=worker, daemon=True).start()
