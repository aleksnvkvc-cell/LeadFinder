"""Website review, WebDAV publishing and standard HTML contact forms."""
import base64
import json
import time
import uuid
from urllib.error import HTTPError
from html.parser import HTMLParser
from urllib.parse import urlencode, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen


def https_origin(url):
    parts = urlsplit(url)
    if (parts.scheme != "https" or not parts.hostname or parts.username is not None
            or parts.password is not None or any(c.isspace() or c == "\\" for c in url)):
        raise ValueError("Unesi pun HTTPS URL bez korisničkih podataka.")
    return parts.hostname.lower(), parts.port or 443


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.viewport = False
        self.challenge = False
        self.legacy = set()
        self.forms = []
        self.current = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        marker = " ".join(attrs.get(key) or "" for key in ("src", "class", "id")).lower()
        if "data-sitekey" in attrs or any(word in marker for word in ("captcha", "turnstile")):
            self.challenge = True
        if tag == "meta" and (attrs.get("name") or "").lower() == "viewport":
            self.viewport = bool(attrs.get("content"))
        if tag in {"font", "center", "marquee", "frameset"}:
            self.legacy.add(tag)
        if tag == "form":
            self.current = [attrs, []]
            self.forms.append(self.current)
        if self.current and tag in {"input", "textarea", "select"} and "disabled" not in attrs:
            self.current[1].append((tag, attrs))

    def handle_endtag(self, tag):
        if tag == "form":
            self.current = None


def inspect_page(url):
    with urlopen(Request(url, headers={"User-Agent": "LeadFinderAI/0.4"}), timeout=8) as response:
        if response.headers.get_content_type() != "text/html":
            raise ValueError("Stranica ne vraća HTML.")
        raw = response.read(1_000_001)
        if len(raw) > 1_000_000:
            raise ValueError("HTML prelazi limit za pregled.")
        page = Page()
        page.feed(raw.decode(response.headers.get_content_charset() or "utf-8", errors="replace"))
        return response.url, page


def review_website(url, sr):
    final_url, page = inspect_page(url)
    hints = []
    if not page.viewport:
        hints.append("Dodati prilagodljiv prikaz za telefone." if sr else "Add a responsive mobile layout.")
    if page.legacy:
        hints.append("Zameniti zastarele HTML elemente modernim rasporedom."
                     if sr else "Replace legacy HTML elements with a modern layout.")
    if urlsplit(final_url).scheme != "https":
        hints.append("Prebaciti sajt na HTTPS." if sr else "Move the website to HTTPS.")
    return " ".join(hints)


def publish_preview(page, put_base, public_base, authorization):
    https_origin(put_base)
    https_origin(public_base)
    if any(urlsplit(base).query or urlsplit(base).fragment for base in (put_base, public_base)):
        raise ValueError("Adresa direktorijuma mora biti bez upita i fragmenta.")
    filename = "preview-" + uuid.uuid4().hex + ".html"
    headers = {"Content-Type": "text/html; charset=utf-8", "If-None-Match": "*"}
    if authorization:
        headers["Authorization"] = authorization
    payload = page.encode("utf-8")
    request = Request(put_base.rstrip("/") + "/" + filename, payload, headers, method="PUT")
    with build_opener(NoRedirect()).open(request, timeout=12):
        pass
    public_url = public_base.rstrip("/") + "/" + filename
    with urlopen(public_url, timeout=12) as response:
        if response.read(len(payload) + 1) != payload:
            raise ValueError("Javni link ne vraća kopiju poslatog HTML-a.")
    return public_url


def contact_payload(url, sender, email, subject, body):
    origin = https_origin(url)
    final_url, page = inspect_page(url)
    if https_origin(final_url) != origin:
        raise ValueError("Kontakt stranica je preusmerena na drugi domen.")
    if page.challenge:
        raise ValueError("Kontakt forma zahteva proveru u pregledaču.")
    candidates = []
    for attrs, controls in page.forms:
        if ((attrs.get("method") or "").lower() != "post"
                or (attrs.get("enctype") or "application/x-www-form-urlencoded").lower()
                != "application/x-www-form-urlencoded"):
            continue
        target = urljoin(final_url, attrs.get("action") or final_url)
        try:
            if https_origin(target) != origin:
                continue
        except ValueError:
            continue
        fields = {}
        roles = set()
        unsupported = False
        for tag, field in controls:
            name = field.get("name")
            if not name:
                continue
            kind = (field.get("type") or "text").lower()
            label = " ".join((name, field.get("id") or "", field.get("autocomplete") or "")).lower()
            if any(word in label for word in ("captcha", "turnstile", "honeypot")):
                unsupported = True
                break
            if tag == "input" and kind == "hidden":
                fields[name] = field.get("value") or ""
            elif tag == "textarea" and any(word in label for word in ("message", "poruka", "comment")):
                fields[name] = body
                roles.add("message")
            elif tag == "input" and (kind == "email" or "email" in label):
                fields[name] = email
                roles.add("email")
            elif tag == "input" and kind == "text" and any(word in label for word in ("subject", "naslov")):
                fields[name] = subject
                roles.add("subject")
            elif tag == "input" and kind == "text" and any(word in label for word in ("name", "ime")):
                fields[name] = sender
            elif kind in {"password", "file"} or "required" in field:
                unsupported = True
                break
        if not unsupported and {"email", "message"} <= roles:
            candidates.append((target, fields))
    if len(candidates) != 1:
        raise ValueError("Forma traži ručni unos. Potrebna je jedna prepoznatljiva standardna HTML forma.")
    return candidates[0]


def submit_contact(target, fields):
    request = Request(target, urlencode(fields).encode("utf-8"), method="POST")
    with build_opener(NoRedirect()).open(request, timeout=12) as response:
        return response.status

PAGES_REPO = "aleksnvkvc-cell/redesign-demo"
PAGES_BASE = "https://aleksnvkvc-cell.github.io/redesign-demo/"


def publish_github_preview(page, token):
    filename = "preview-" + uuid.uuid4().hex + ".html"
    payload = page.encode("utf-8")
    request = Request(
        f"https://api.github.com/repos/{PAGES_REPO}/contents/{filename}",
        json.dumps({
            "message": "Publish a redesign preview",
            "content": base64.b64encode(payload).decode("ascii"),
            "branch": "main",
        }).encode("utf-8"),
        {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
        },
        method="PUT",
    )
    opener = build_opener(NoRedirect())
    with opener.open(request, timeout=12) as response:
        if response.status != 201:
            raise ValueError(f"GitHub nije potvrdio kreiranje fajla (HTTP {response.status}).")

    public_url = PAGES_BASE + filename
    for attempt in range(12):
        if attempt:
            time.sleep(5)
        try:
            with opener.open(public_url, timeout=5) as response:
                if response.read(len(payload) + 1) == payload:
                    return public_url
        except HTTPError as error:
            if error.code != 404:
                raise ValueError(f"Demo je upisan, ali Pages vraća HTTP {error.code}. {public_url}") from error
        except OSError as error:
            raise ValueError(f"Demo je upisan. Trenutno ne mogu da proverim link. {public_url}") from error
    raise ValueError(f"Demo je upisan. GitHub Pages još priprema link: {public_url}")
