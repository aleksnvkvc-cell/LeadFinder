"""Morpheus updater for a private GitHub repository.

Checks GitHub Actions, downloads the latest successful Windows executable
into a separate directory and verifies the GitHub artifact ZIP SHA-256 digest.
Never executes the downloaded binary, modifies the currently running EXE or
stores the user's GitHub token.
"""
import hashlib
import json
import os
import re
import shutil
import tempfile
import threading
import webbrowser
import zipfile
from pathlib import Path
from queue import Queue, Empty
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen, HTTPRedirectHandler, build_opener
from urllib.parse import urlsplit

REPOSITORY = "aleksnvkvc-cell/LeadFinder"
BRANCH = "main"
BUILDS_URL = f"https://github.com/{REPOSITORY}/actions/workflows/windows-exe.yml"
API_ROOT = f"https://api.github.com/repos/{REPOSITORY}"
API_URL = f"{API_ROOT}/actions/workflows/windows-exe.yml/runs?branch={quote(BRANCH)}&status=success&per_page=1"
ARTIFACT_NAME = "Morpheus-Windows"
MAX_ZIP_BYTES = 100 * 1024 * 1024
MAX_EXE_BYTES = 120 * 1024 * 1024

try:
    from build_info import BUILD_SHA
except ImportError:
    BUILD_SHA = ""


def _token(token=None):
    return (os.environ.get("LEADFINDER_GITHUB_TOKEN", "") if token is None else token).strip()


def _headers(token):
    return {
        "Authorization": "Bearer " + token,
        "Accept": "application/vnd.github+json",
        "User-Agent": "Morpheus-Updater/1.0",
        "X-GitHub-Api-Version": "2022-11-28",
    }


class ArtifactRedirect(HTTPRedirectHandler):
    """Restrict archive redirection and strip the private GitHub token."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urlsplit(newurl)
        hostname = (target.hostname or "").lower()
        if target.scheme != "https" or not (
            hostname in ("api.github.com", "github.com")
            or hostname.endswith(".githubusercontent.com")
            or hostname.endswith(".blob.core.windows.net")
        ):
            raise ValueError("GitHub artefakt vodi ka nepouzdanom serveru.")
        safe_headers = {key: value for key, value in req.headers.items()
                        if key.lower() not in ("authorization", "cookie")}
        return Request(newurl, headers=safe_headers)


def _json(url, token, opener=urlopen):
    with opener(Request(url, headers=_headers(token)), timeout=25) as response:
        payload = json.load(response)
    if not isinstance(payload, dict):
        raise ValueError("GitHub nije vratio ispravan JSON.")
    return payload


def _latest(token, opener=urlopen):
    response = _json(API_URL, token, opener)
    runs = response.get("workflow_runs")
    if not isinstance(runs, list) or not runs or not isinstance(runs[0], dict):
        raise ValueError("Nema uspešnog Windows build-a.")
    run = runs[0]
    sha, run_id = run.get("head_sha"), run.get("id")
    if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise ValueError("GitHub nije vratio ispravan commit SHA.")
    if not isinstance(run_id, int) or run_id < 1:
        raise ValueError("GitHub nije vratio ispravan ID build-a.")
    return sha, run_id


def _newer_than_current(token, current_sha, target_sha, opener=urlopen):
    if current_sha == target_sha:
        return False
    if not re.fullmatch(r"[0-9a-f]{40}", current_sha or ""):
        # Older builds without embedded SHA can download a first-time update.
        return True
    comparison = _json(
        f"{API_ROOT}/compare/{current_sha}...{target_sha}", token, opener
    )
    return comparison.get("status") in ("ahead",)


def check_for_updates(token=None, current_sha=None, opener=urlopen):
    """Return (status, GitHub URL, explanatory text)."""
    token = _token(token)
    current_sha = BUILD_SHA if current_sha is None else current_sha
    if not token:
        return ("authentication_needed", BUILDS_URL,
                "Repozitorijum je privatan. Za preuzimanje postavi "
                "LEADFINDER_GITHUB_TOKEN sa pravima za čitanje Actions/Contents.")
    try:
        target_sha, run_id = _latest(token, opener)
        link = f"https://github.com/{REPOSITORY}/actions/runs/{run_id}"
        if current_sha == target_sha:
            return ("up_to_date", link, "Koristiš najnoviji uspešan Windows build.")
        if not _newer_than_current(token, current_sha, target_sha, opener):
            return ("up_to_date", link,
                    "Nema novijeg build-a u odnosu na instaliranu verziju.")
        return ("update_available", link,
                "Nova verzija je dostupna. Preuzeti Morpheus.exe sa GitHub-a?")
    except HTTPError as error:
        if error.code in (401, 403, 404):
            return ("authentication_needed", BUILDS_URL,
                    "GitHub nije dozvolio pristup. Proveri token sa pravom "
                    "čitanja privatnog repozitorijuma i Actions artefakata.")
        return ("error", BUILDS_URL, f"GitHub API HTTP {error.code}.")
    except (URLError, TimeoutError, OSError, ValueError, TypeError):
        return ("error", BUILDS_URL,
                "Provera nije uspela. Proveri internet i GitHub Actions.")


def _artifact(token, run_id, opener=urlopen):
    listing = _json(f"{API_ROOT}/actions/runs/{run_id}/artifacts?per_page=100", token, opener)
    arts = listing.get("artifacts")
    if not isinstance(arts, list):
        raise ValueError("Neispravna lista artefakata.")
    matches = [a for a in arts if isinstance(a, dict) and
               a.get("name") == ARTIFACT_NAME and a.get("expired") is False]
    if len(matches) != 1:
        raise ValueError("Nema jednog važećeg Morpheus-Windows artefakta.")
    item = matches[0]
    ident = item.get("id")
    digest = item.get("digest")
    if not isinstance(ident, int) or ident < 1:
        raise ValueError("Neispravan ID artefakta.")
    # GitHub provides a zip archive digest for newer artifacts.
    if not isinstance(digest, str) or not re.fullmatch(r"sha256:[a-f0-9]{64}", digest):
        raise ValueError("Nije dostupan pouzdan SHA-256 digest. Preuzimanje je zaustavljeno.")
    return ident, digest[7:]


def download_update(token=None, destination=None, opener=urlopen):
    """Retrieve, digest-check and extract a single Morpheus.exe into a staging dir.

    Does not execute or silently install binaries; safely stage for manual swap.
    """
    token = _token(token)
    if not token:
        raise PermissionError("Nedostaje GitHub token za privatni repozitorijum.")
    sha, run_id = _latest(token, opener)
    if not _newer_than_current(token, BUILD_SHA, sha, opener):
        raise ValueError("Nema novije verzije za preuzimanje.")
    artifact_id, expected_digest = _artifact(token, run_id, opener)
    target_dir = Path(destination or Path.home() / "Downloads" / "Morpheus-Updates")
    target_dir.mkdir(parents=True, exist_ok=True)
    final_path = target_dir / f"Morpheus-{sha[:12]}.exe"
    if final_path.exists():
        raise FileExistsError("Ova verzija je već preuzeta: " + str(final_path))
    fd, zip_name = tempfile.mkstemp(prefix="morpheus-", suffix=".zip", dir=str(target_dir))
    os.close(fd)
    zip_path = Path(zip_name)
    temp_exe = target_dir / f".Morpheus-{sha[:12]}.tmp"
    try:
        request = Request(f"{API_ROOT}/actions/artifacts/{artifact_id}/zip",
                          headers=_headers(token))
        digest = hashlib.sha256()
        size = 0
        with (build_opener(ArtifactRedirect()).open(request, timeout=60) if opener is urlopen else opener(request, timeout=60)) as response, zip_path.open("wb") as handle:
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > MAX_ZIP_BYTES:
                    raise ValueError("Preuzeti ZIP je prevelik.")
                digest.update(chunk)
                handle.write(chunk)
        if digest.hexdigest() != expected_digest:
            raise ValueError("SHA-256 provera nije uspela. Fajl nije sačuvan.")
        with zipfile.ZipFile(zip_path) as archive:
            files = [x for x in archive.infolist() if not x.is_dir()]
            if len(files) != 1 or files[0].filename != "Morpheus.exe":
                raise ValueError("ZIP ne sadrži očekivani Morpheus.exe.")
            if files[0].file_size > MAX_EXE_BYTES:
                raise ValueError("Morpheus.exe je prevelik.")
            with archive.open(files[0]) as src, temp_exe.open("wb") as dst:
                shutil.copyfileobj(src, dst)
        # PE signature checks for basic artifact sanity, NOT Authenticode validation.
        with temp_exe.open("rb") as stream:
            if stream.read(2) != b"MZ":
                raise ValueError("Preuzeti fajl nije Windows executable.")
        temp_exe.replace(final_path)
        return final_path
    finally:
        zip_path.unlink(missing_ok=True)
        temp_exe.unlink(missing_ok=True)


def show_update_dialog(parent):
    """Tk-safe interactive check and optional download, keeping UI responsive."""
    from tkinter import messagebox
    results = Queue(maxsize=1)

    def worker():
        results.put(("check", check_for_updates()))

    def download_worker():
        try:
            results.put(("download", (True, download_update())))
        except Exception as exc:
            results.put(("download", (False, str(exc))))

    def poll():
        if not parent.winfo_exists():
            return
        try:
            phase, payload = results.get_nowait()
        except Empty:
            parent.after(120, poll)
            return
        if phase == "check":
            status, link, description = payload
            if status == "up_to_date":
                messagebox.showinfo("Morpheus Updates", description, parent=parent)
            elif status == "update_available":
                if messagebox.askyesno("Morpheus Updates", description, parent=parent):
                    threading.Thread(target=download_worker, daemon=True).start()
                    parent.after(120, poll)
                return
            else:
                if messagebox.askyesno("Morpheus Updates",
                                       description + "\n\nOtvoriti GitHub Actions?",
                                       parent=parent):
                    webbrowser.open(link)
        else:
            success, output = payload
            if success:
                messagebox.showinfo(
                    "Morpheus Updates",
                    "Nova verzija je proverena i preuzeta:\n" + str(output) +
                    "\n\nZatvori Morpheus i zameni stari EXE novim. "
                    "Nema automatskog pokretanja preuzetog fajla.",
                    parent=parent)
            else:
                messagebox.showerror("Morpheus Updates", output, parent=parent)

    threading.Thread(target=worker, daemon=True).start()
    parent.after(120, poll)
