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
    detail TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_outreach_delivery_sent ON outreach_delivery(sent_at);
"""


class DeliveryError(RuntimeError):
    pass


def ensure_delivery_table(db):
    db.executescript(DELIVERY_SCHEMA)


def config_from_env():
    host = os.environ.get("MORPHEUS_SMTP_HOST", "").strip()
    port_raw = os.environ.get("MORPHEUS_SMTP_PORT", "587").strip()
    user = os.environ.get("MORPHEUS_SMTP_USER", "").strip()
    password = os.environ.get("MORPHEUS_SMTP_PASSWORD", "")
    sender = os.environ.get("MORPHEUS_FROM_EMAIL", user).strip()
    try:
        port = int(port_raw)
    except ValueError as e:
        raise DeliveryError("SMTP port mora biti broj.") from e
    if not host or not 0 < port <= 65535 or not user or not password:
        raise DeliveryError(
            "Podesi MORPHEUS_SMTP_HOST, MORPHEUS_SMTP_PORT, "
            "MORPHEUS_SMTP_USER i MORPHEUS_SMTP_PASSWORD u Windows okruženju."
        )
    if not _email_valid(sender):
        raise DeliveryError("MORPHEUS_FROM_EMAIL nije ispravna email adresa.")
    if port not in (465, 587):
        raise DeliveryError("Koristi SMTP port 465 (TLS) ili 587 (STARTTLS).")
    return host, port, user, password, sender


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
                    subject=candidate[2]), ""
    return None, reason


def send_one(db_path, *, smtp_factory=None):
    """Attempt one already approved email. Configured transport is mandatory.

    Records delivery attempt before sending, so retries after crashes never
    silently duplicate an email. Failure requires explicit human review.
    """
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
                INSERT INTO outreach_delivery(osm_id,recipient,subject,state,attempted_at)
                VALUES(?,?,?,'sending',?)
            """, (lead_id, recipient, subject, now.isoformat(timespec="seconds")))
        message = EmailMessage()
        message["From"] = sender
        message["To"] = recipient
        message["Subject"] = subject
        message.set_content(body)
        transport = smtp_factory or (smtplib.SMTP_SSL if port == 465 else smtplib.SMTP)
        try:
            client = transport(host, port, timeout=20, context=ssl.create_default_context()) if port == 465 and smtp_factory is None else transport(host, port, timeout=20)
            with client as smtp:
                if port == 587:
                    smtp.ehlo()
                    smtp.starttls(context=ssl.create_default_context())
                    smtp.ehlo()
                smtp.login(user, password)
                smtp.send_message(message)
        except (smtplib.SMTPException, OSError, TimeoutError) as error:
            # Could have reached the SMTP provider; never retry without review.
            with db:
                db.execute("UPDATE outreach_delivery SET state='needs_review',detail=? WHERE osm_id=?",
                           (f"{type(error).__name__}: {str(error)[:240]}", lead_id))
            return False, "Neuspešno/neizvesno slanje; potrebna ručna provera u Sent folderu."
        with db:
            db.execute(
                "UPDATE outreach_delivery SET state='sent',sent_at=?,detail='SMTP accepted' WHERE osm_id=?",
                (_utc_now().isoformat(timespec="seconds"), lead_id)
            )
        return True, f"SMTP prihvatio poruku za {recipient}. Proveri isporuku u pošti."
    finally:
        db.close()


def delivery_stats(db):
    ensure_delivery_table(db)
    rows = db.execute("SELECT state,COUNT(*) FROM outreach_delivery GROUP BY state").fetchall()
    return dict(rows)
