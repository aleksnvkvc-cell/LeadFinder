"""Opt-in, approval-only SMTP dispatch for Morpheus.

Only manually verified and individually approved contacts can enter this queue.
No harvesting, automatic lead approvals, or unattended server-side sending.
Never re-send a delivery record automatically, including failed/uncertain attempts.
"""
import os
import re
import smtplib
import sqlite3
import ssl
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import parseaddr

DAILY_LIMIT = 10
MIN_SECONDS_BETWEEN = 60

DELIVERY_SCHEMA = """
CREATE TABLE IF NOT EXISTS outreach_delivery (
    osm_id TEXT PRIMARY KEY REFERENCES global_leads(osm_id),
    recipient TEXT NOT NULL,
    subject TEXT NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('sending','sent','needs_review')),
    attempted_at TEXT NOT NULL,
    sent_at TEXT,
    detail TEXT NOT NULL DEFAULT '',
    body TEXT NOT NULL DEFAULT '',
    transport_message_id TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_outreach_delivery_sent ON outreach_delivery(sent_at);
"""


class DeliveryError(RuntimeError):
    pass


def ensure_delivery_table(db):
    db.executescript(DELIVERY_SCHEMA)
    columns = {row[1] for row in db.execute("PRAGMA table_info(outreach_delivery)")}
    for name in ("body", "transport_message_id"):
        if name not in columns:
            db.execute(f"ALTER TABLE outreach_delivery ADD COLUMN {name} TEXT NOT NULL DEFAULT ''")


def delivery_history(db, limit=100):
    """Show exact attempted message text and provider receipt when available."""
    ensure_delivery_table(db)
    return db.execute("""
        SELECT recipient, subject, body, state, attempted_at, sent_at,
               detail, transport_message_id
        FROM outreach_delivery
        ORDER BY attempted_at DESC, rowid DESC LIMIT ?
    """, (max(1, min(500, int(limit))),)).fetchall()



def validate_smtp_config(host, port, user, password, sender):
    """Fail closed for malformed credentials and unsupported plaintext ports."""
    if not isinstance(host, str) or not re.fullmatch(
        r"(?=.{1,253}$)[A-Za-z0-9.-]+", host
    ) or host.startswith(("-", ".")) or host.endswith(("-", ".")) or ".." in host:
        raise DeliveryError("Neispravan SMTP server.")
    if not isinstance(port, int) or port not in (465, 587):
        raise DeliveryError("Dozvoljeni su samo SMTP portovi 465 (TLS) i 587 (STARTTLS).")
    if not _email_valid(user) or not _email_valid(sender):
        raise DeliveryError("SMTP korisnik i adresa pošiljaoca moraju biti ispravni emailovi.")
    if not isinstance(password, str) or not password or any(c in password for c in "\r\n\x00"):
        raise DeliveryError("Nedostaje ispravna SMTP lozinka.")
    return host, port, user, password, sender


def config_from_env():
    """Use complete launch-environment overrides, otherwise Windows DPAPI vault."""
    keys = ("MORPHEUS_SMTP_HOST", "MORPHEUS_SMTP_PORT",
            "MORPHEUS_SMTP_USER", "MORPHEUS_SMTP_PASSWORD",
            "MORPHEUS_FROM_EMAIL")
    supplied = any(os.environ.get(key, "").strip() for key in keys)
    if supplied:
        host = os.environ.get(keys[0], "").strip()
        port_raw = os.environ.get(keys[1], "587").strip()
        user = os.environ.get(keys[2], "").strip()
        password = os.environ.get(keys[3], "")
        sender = os.environ.get(keys[4], user).strip()
        try:
            port = int(port_raw)
        except ValueError as error:
            raise DeliveryError("SMTP port mora biti broj.") from error
        if not host or not user or not password:
            raise DeliveryError("SMTP promenljive nisu kompletne; ili ih ukloni ili koristi Email Settings.")
        return validate_smtp_config(host, port, user, password, sender)

    from morpheus_secure_settings import load_settings
    saved = load_settings()
    if saved is None:
        raise DeliveryError("SMTP nije podešen. Otvori EMAIL SETTINGS i sačuvaj Gmail podatke.")
    return validate_smtp_config(*saved)


def check_transport_config():
    """Verify local OAuth connection exists or SMTP credentials are configured."""
    from morpheus_google_oauth import has_connection, configured_google_sender
    if has_connection():
        return "Gmail OAuth2: " + configured_google_sender()
    config_from_env()
    return "SMTP"


def _email_valid(value):
    if not isinstance(value, str) or not value or any(c in value for c in "\r\n,;"):
        return False
    name, parsed = parseaddr(value)
    return not name and parsed == value and bool(re.fullmatch(
        r"[^@\s<>]+@[^@\s<>]+\.[A-Za-z0-9-]{2,}", value
    ))


def _utc_now():
    return datetime.now(timezone.utc)


def _eligible(db, now):
    """Read one approved unsent message; never send two to the same OSM id."""
    since = now.date().isoformat() + "T00:00:00"
    attempts_today = db.execute(
        "SELECT COUNT(*) FROM outreach_delivery WHERE attempted_at >= ?", (since,)
    ).fetchone()[0]
    if attempts_today >= DAILY_LIMIT:
        return None, "Dnevni limit je dostignut (10 pokušaja)."
    last = db.execute("SELECT attempted_at FROM outreach_delivery ORDER BY attempted_at DESC LIMIT 1").fetchone()
    if last:
        try:
            elapsed = (now - datetime.fromisoformat(last[0])).total_seconds()
        except ValueError:
            elapsed = 0
        if elapsed < MIN_SECONDS_BETWEEN:
            return None, "Pauza između poruka: najmanje 60 sekundi."
    candidate = db.execute("""
        SELECT l.osm_id,l.email,d.subject,d.body
        FROM outreach_drafts d
        JOIN global_leads l USING(osm_id)
        LEFT JOIN outreach_delivery sent USING(osm_id)
        WHERE d.status='approved'
          AND l.contact_permission='verified'
          AND l.do_not_contact=0
          AND l.website_status='not_listed_in_osm'
          AND trim(l.email)<>''
          AND sent.osm_id IS NULL
          AND NOT EXISTS (
            SELECT 1 FROM outreach_delivery prior
            WHERE lower(trim(prior.recipient)) = lower(trim(l.email))
          )
        ORDER BY d.updated_at,l.name LIMIT 1
    """).fetchone()
    if not candidate:
        return None, "Nema novih, ručno odobrenih ponuda za slanje."
    if not _email_valid(candidate[1]):
        return None, "Prvi odobreni kontakt nema ispravnu adresu: " + candidate[0]
    return candidate, ""


def next_eligible_preview(db):
    ensure_delivery_table(db)
    candidate, reason = _eligible(db, _utc_now())
    if candidate:
        return dict(osm_id=candidate[0], recipient=candidate[1],
                    subject=candidate[2], body=candidate[3]), ""
    return None, reason


def send_one(db_path, *, smtp_factory=None):
    """Attempt one already approved email. Configured transport is mandatory.

    Records delivery attempt before sending, so retries after crashes never
    silently duplicate an email. Failure requires explicit human review.
    """
    from morpheus_google_oauth import has_connection, configured_google_sender
    use_google = has_connection()
    if use_google:
        sender = configured_google_sender()
        host = port = user = password = None
    else:
        host, port, user, password, sender = config_from_env()
    from leadfinder_global import connect
    db = connect(str(db_path))
    try:
        ensure_delivery_table(db)
        now = _utc_now()
        with db:
            candidate, reason = _eligible(db, now)
            if not candidate:
                return False, reason
            lead_id, recipient, subject, body = candidate
            db.execute("""
                INSERT INTO outreach_delivery(osm_id,recipient,subject,state,attempted_at,body)
                VALUES(?,?,?,'sending',?,?)
            """, (lead_id, recipient, subject, now.isoformat(timespec="seconds"), body))
        message = EmailMessage()
        message["From"] = sender
        message["To"] = recipient
        message["Subject"] = subject
        message.set_content(body)
        transport_id = ''
        try:
            if use_google:
                from morpheus_google_oauth import send_via_gmail
                transport_id = send_via_gmail(message)
            else:
                transport = smtp_factory or (smtplib.SMTP_SSL if port == 465 else smtplib.SMTP)
                tls_context = ssl.create_default_context()
                tls_context.minimum_version = ssl.TLSVersion.TLSv1_2
                client = (transport(host, port, timeout=20, context=tls_context)
                          if port == 465 and smtp_factory is None
                          else transport(host, port, timeout=20))
                with client as smtp:
                    if port == 587:
                        smtp.ehlo()
                        smtp.starttls(context=tls_context)
                        smtp.ehlo()
                    smtp.login(user, password)
                    smtp.send_message(message)
        except Exception as error:
            # Gmail API / OAuth errors can occur after remote acceptance; no auto-retry.
            # Could have reached the SMTP provider; never retry without review.
            with db:
                db.execute("UPDATE outreach_delivery SET state='needs_review',detail=? WHERE osm_id=?",
                           (type(error).__name__, lead_id))
            return False, "Neuspešno/neizvesno slanje; potrebna ručna provera u Sent folderu."
        with db:
            db.execute(
                "UPDATE outreach_delivery SET state='sent',sent_at=?,detail=?,transport_message_id=? WHERE osm_id=?",
                (_utc_now().isoformat(timespec="seconds"), "Gmail API accepted" if use_google else "SMTP accepted", transport_id, lead_id)
            )
        receipt = f" | Gmail ID: {transport_id}" if transport_id else ""
        return True, f"{'Gmail API' if use_google else 'SMTP'} prihvatio poruku za {recipient}{receipt}. Isporuka u inbox nije potvrđena."
    finally:
        db.close()


def delivery_stats(db):
    ensure_delivery_table(db)
    rows = db.execute("SELECT state,COUNT(*) FROM outreach_delivery GROUP BY state").fetchall()
    return dict(rows)
