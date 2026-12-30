"""Google OAuth2 desktop authorization and Gmail API send-only transport.

No App Password. A user-controlled Google Cloud Desktop OAuth client is
required. Authorization uses system browser + PKCE + localhost callback.
OAuth token material is DPAPI-encrypted under the signed-in Windows account.
"""
import base64
import json
import os
from pathlib import Path

from morpheus_secure_settings import _protect, SecureSettingsError

SCOPES = ("https://www.googleapis.com/auth/gmail.send",)
OAUTH_STORE = Path.home() / ".morpheus-google-oauth.json"
GMAIL_SEND_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"


class GoogleOAuthError(RuntimeError):
    pass


def _validate_client(client):
    if not isinstance(client, dict) or set(client) != {"installed"}:
        raise GoogleOAuthError("Izaberi JSON za Google OAuth klijent tipa Desktop app.")
    installed = client["installed"]
    if not isinstance(installed, dict):
        raise GoogleOAuthError("Neispravan Desktop OAuth JSON.")
    cid = installed.get("client_id")
    if not isinstance(cid, str) or not cid.endswith(".apps.googleusercontent.com"):
        raise GoogleOAuthError("Neispravan Desktop OAuth Client ID.")
    if installed.get("auth_uri") != "https://accounts.google.com/o/oauth2/auth":
        # Google exports may use oauth2/auth, or auth; see allowed values below.
        if installed.get("auth_uri") not in (
            "https://accounts.google.com/o/oauth2/v2/auth",
            "https://accounts.google.com/o/oauth2/auth",
        ):
            raise GoogleOAuthError("OAuth autorizacija mora biti na Google domeni.")
    if installed.get("token_uri") != "https://oauth2.googleapis.com/token":
        raise GoogleOAuthError("OAuth token server nije Google.")
    return client


def has_connection():
    return OAUTH_STORE.is_file()


def _write_vault(client, credential_json, sender):
    payload = json.dumps({
        "schema": 1, "client": _validate_client(client),
        "credentials": json.loads(credential_json),
        "sender": sender,
    }).encode("utf-8")
    encrypted = _protect(payload)
    path = OAUTH_STORE
    temp = path.with_name(path.name + ".tmp")
    try:
        with temp.open("w", encoding="utf-8") as stream:
            json.dump({"schema": 1,
                       "encrypted": base64.b64encode(encrypted).decode("ascii")}, stream)
        os.replace(temp, path)
    finally:
        try:
            temp.unlink(missing_ok=True)
        except OSError:
            pass


def _read_vault():
    try:
        wrapper = json.loads(OAUTH_STORE.read_text(encoding="utf-8"))
        if wrapper["schema"] != 1:
            raise ValueError("unsupported schema")
        cipher = base64.b64decode(wrapper["encrypted"], validate=True)
        info = json.loads(_protect(cipher, decrypt=True).decode("utf-8"))
        if info["schema"] != 1:
            raise ValueError("unsupported schema")
        return _validate_client(info["client"]), info["credentials"], info["sender"]
    except (OSError, ValueError, KeyError, TypeError, UnicodeError,
            SecureSettingsError) as error:
        raise GoogleOAuthError(
            "Google OAuth konekcija je oštećena ili nije dostupna ovom Windows korisniku. "
            "Poveži Google ponovo."
        ) from error


def connect_google(client_json_file, sender):
    """Interactive account grant; call from a worker thread, never UI thread."""
    from google_auth_oauthlib.flow import InstalledAppFlow
    from morpheus_mailer import _email_valid
    if not _email_valid(sender):
        raise GoogleOAuthError("Unesi ispravnu Gmail adresu pošiljaoca.")
    path = Path(client_json_file)
    if not path.is_file() or path.stat().st_size > 65536:
        raise GoogleOAuthError("Neispravna ili prevelika OAuth JSON datoteka.")
    try:
        config = _validate_client(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError, UnicodeError) as error:
        raise GoogleOAuthError("Nije moguće pročitati Google OAuth JSON datoteku.") from error
    flow = InstalledAppFlow.from_client_config(
        config, scopes=list(SCOPES), autogenerate_code_verifier=True
    )
    credentials = flow.run_local_server(
        host="127.0.0.1", port=0, open_browser=True, timeout_seconds=180,
        success_message="Morpheus je povezan. Možete zatvoriti ovaj prozor."
    )
    if not credentials.refresh_token:
        raise GoogleOAuthError(
            "Google nije izdao refresh token. Ukloni raniju autorizaciju aplikacije "
            "u Google Account podešavanjima pa poveži ponovo."
        )
    if not set(SCOPES).issubset(set(credentials.scopes or [])):
        raise GoogleOAuthError("Google nije odobrio Gmail slanje.")
    _write_vault(config, credentials.to_json(), sender)
    return True


def disconnect_google():
    try:
        OAUTH_STORE.unlink(missing_ok=True)
    except OSError as error:
        raise GoogleOAuthError("Nije moguće ukloniti Google OAuth konekciju.") from error


def _credentials():
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request
    client, saved, sender = _read_vault()
    installed = client["installed"]
    # Construct only the fields needed by Google; refresh_token is in DPAPI vault.
    try:
        credentials = Credentials.from_authorized_user_info(saved, scopes=list(SCOPES))
        if not credentials.refresh_token:
            raise GoogleOAuthError("Google konekcija nema refresh token.")
        if credentials.client_id != installed["client_id"]:
            raise GoogleOAuthError("Google OAuth Client ID se ne poklapa.")
        if credentials.expired or not credentials.valid:
            credentials.refresh(Request())
            _write_vault(client, credentials.to_json(), sender)
    except GoogleOAuthError:
        raise
    except Exception as error:
        raise GoogleOAuthError(
            "Google pristup je istekao ili odbijen. Poveži Google ponovo."
        ) from error
    return credentials


def send_via_gmail(message):
    """Submit a single MIME message using gmail.send; never request inbox access."""
    from google.auth.transport.requests import AuthorizedSession
    credentials = _credentials()
    session = AuthorizedSession(credentials)
    raw = base64.urlsafe_b64encode(message.as_bytes()).decode("ascii")
    try:
        response = session.post(GMAIL_SEND_URL, json={"raw": raw}, timeout=25)
        response.raise_for_status()
        result = response.json()
        if not isinstance(result, dict) or not result.get("id"):
            raise GoogleOAuthError("Gmail nije potvrdio identifikator poruke.")
        return result["id"]
    except GoogleOAuthError:
        raise
    except Exception as error:
        raise GoogleOAuthError(
            "Gmail API nije potvrdio slanje. Proveri Gmail Sent pre nove poruke."
        ) from error
    finally:
        session.close()


def configured_google_sender():
    """User-configured From; Gmail API enforces account / send-as authorization."""
    return _read_vault()[2]
