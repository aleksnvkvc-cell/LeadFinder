"""Pre-flight screening and opt-in list import for the Morpheus outreach queue.

This module does NOT infer permission from OpenStreetMap metadata. The user
supplies pre-existing, documented opt-in records; only exact email matches
already present in the lead database are eligible for automatic draft
preparation and SMTP delivery.
"""
import csv
import re
from datetime import datetime, timezone
from pathlib import Path

from leadfinder_global import make_draft, approve
from morpheus_mailer import _email_valid, ensure_delivery_table

CONSENT_SCHEMA = """
CREATE TABLE IF NOT EXISTS outreach_opt_in (
    email TEXT PRIMARY KEY COLLATE NOCASE,
    consent_source TEXT NOT NULL,
    consent_at TEXT NOT NULL,
    recorded_at TEXT NOT NULL
);
"""

REQUIRED_COLUMNS = ("email", "consent_source", "consent_at")
MAX_ROWS = 500


def ensure_consent_table(db):
    db.executescript(CONSENT_SCHEMA)


def validate_optin_record(row):
    email = (row.get("email") or "").strip().lower()
    source = (row.get("consent_source") or "").strip()
    at = (row.get("consent_at") or "").strip()
    if not _email_valid(email):
        raise ValueError("Neispravna email adresa")
    if not 8 <= len(source) <= 300 or any(ch in source for ch in "\r\n"):
        raise ValueError("Navedi konkretan, dokumentovan izvor pristanka (8–300 znakova)")
    # Only UTC-aware ISO timestamps: no invented dates or ambiguous locale.
    try:
        when = datetime.fromisoformat(at.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("Datum pristanka mora biti ISO 8601, npr. 2026-12-01T12:00:00+00:00") from exc
    now = datetime.now(timezone.utc)
    if when.tzinfo is None or when.astimezone(timezone.utc) > now:
        raise ValueError("Pristanak zahteva vremensku zonu i datum u prošlosti")
    return email, source, when.astimezone(timezone.utc).isoformat(timespec="seconds")


def import_optin_csv(db, csv_path, sender):
    """Import documented opt-ins and auto-prepare matching outreach drafts.

    Only emails already in global_leads are matched. Existing opt-outs,
    sends, non-matching addresses and website-listed leads remain untouched.
    """
    if not sender.strip():
        raise ValueError("Unesi naziv/potpis pošiljaoca.")
    path = Path(csv_path)
    if path.stat().st_size > 250_000:
        raise ValueError("Prevelik CSV fajl (maks. 250 KB)")
    ensure_consent_table(db)
    ensure_delivery_table(db)
    with path.open("r", newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        if not reader.fieldnames or not all(col in reader.fieldnames for col in REQUIRED_COLUMNS):
            raise ValueError("CSV mora imati kolone: email,consent_source,consent_at")
        records = []
        seen = set()
        for index, row in enumerate(reader, start=1):
            if index > MAX_ROWS:
                raise ValueError("Najviše 500 redova po uvozu.")
            record = validate_optin_record(row)
            if record[0] in seen:
                continue
            seen.add(record[0])
            records.append(record)
    eligible = []
    # Check all records before mutating database; keep audit of imported consent.
    for email, source, at in records:
        candidates = db.execute("""
            SELECT l.osm_id
            FROM global_leads l LEFT JOIN outreach_delivery d USING(osm_id)
            WHERE lower(trim(l.email))=? AND l.do_not_contact=0
                  AND l.website_status='not_listed_in_osm'
                  AND d.osm_id IS NULL
            ORDER BY l.osm_id
        """, (email,)).fetchall()
        if len(candidates) == 1:
            eligible.append((candidates[0][0], email))
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with db:
        for email, source, at in records:
            db.execute("""
                INSERT INTO outreach_opt_in(email,consent_source,consent_at,recorded_at)
                VALUES (?,?,?,?)
                ON CONFLICT(email) DO UPDATE SET
                    consent_source=excluded.consent_source,
                    consent_at=excluded.consent_at,
                    recorded_at=excluded.recorded_at
            """, (email, source, at, stamp))
        for lead_id, email in eligible:
            db.execute(
                "UPDATE global_leads SET contact_permission='verified' "
                "WHERE osm_id=? AND lower(trim(email))=? AND do_not_contact=0",
                (lead_id, email),
            )
            # Existing approved records should not be overwritten.
            old = db.execute(
                "SELECT status FROM outreach_drafts WHERE osm_id=?", (lead_id,)
            ).fetchone()
            if not old or old[0] == "draft":
                make_draft(db, lead_id, sender)
                approve(db, lead_id)
    return {
        "imported": len(records),
        "prepared": len(eligible),
        "unmatched": len(records) - len(eligible),
    }


def check_candidate_health(db):
    """Read-only technical audit; never equate an address with permission."""
    ensure_consent_table(db)
    ensure_delivery_table(db)
    rows = db.execute("""
        SELECT l.osm_id, l.email, l.do_not_contact, l.website_status,
               l.contact_permission, COALESCE(d.status,''),
               o.email AS consent_email, x.osm_id AS sent_id
        FROM global_leads l
        LEFT JOIN outreach_drafts d USING(osm_id)
        LEFT JOIN outreach_opt_in o ON lower(trim(l.email))=lower(o.email)
        LEFT JOIN outreach_delivery x USING(osm_id)
    """).fetchall()
    summary = {"ready": 0, "missing_consent": 0, "invalid_email": 0,
               "opt_out": 0, "already_attempted": 0, "other": 0}
    for _, email, blocked, website_status, permission, draft, consent, sent in rows:
        if blocked:
            summary["opt_out"] += 1
        elif sent:
            summary["already_attempted"] += 1
        elif not _email_valid(email):
            summary["invalid_email"] += 1
        elif not consent:
            summary["missing_consent"] += 1
        elif website_status == "not_listed_in_osm" and permission == "verified" and draft == "approved":
            summary["ready"] += 1
        else:
            summary["other"] += 1
    return summary
