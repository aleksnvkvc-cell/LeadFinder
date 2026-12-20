"""Global lead search and approval-first outreach queue.

Usage:
  python leadfinder_global.py scan --country GB --city London --category dentist
  python leadfinder_global.py list --status not_listed_in_osm
  python leadfinder_global.py draft --id way/123 --sender "Your Studio"
  python leadfinder_global.py approve --id way/123
  python leadfinder_global.py export-drafts proposals.csv

No email is sent by this script. Approved drafts are exported for manual review.
"""
import argparse
import csv
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from global_search import CATEGORIES, FIELDS, scan, valid_country, validate

SCHEMA = """
CREATE TABLE IF NOT EXISTS global_leads (
    osm_id TEXT PRIMARY KEY, name TEXT NOT NULL, country TEXT NOT NULL,
    city TEXT NOT NULL, category TEXT NOT NULL, address TEXT NOT NULL,
    phone TEXT NOT NULL, email TEXT NOT NULL, website TEXT NOT NULL,
    osm_url TEXT NOT NULL, language TEXT NOT NULL,
    website_status TEXT NOT NULL,
    contact_permission TEXT NOT NULL DEFAULT 'unverified',
    do_not_contact INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS outreach_drafts (
    osm_id TEXT PRIMARY KEY REFERENCES global_leads(osm_id),
    subject TEXT NOT NULL, body TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'draft',
    updated_at TEXT NOT NULL
);
"""
SUBJECTS = {
    "sr": "Predlog za bolju online prezentaciju",
    "en": "A website idea for your business",
    "de": "Eine Idee für Ihre Website",
    "fr": "Une idée pour votre site web",
    "nl": "Een idee voor uw website",
    "it": "Un'idea per il vostro sito web",
    "es": "Una idea para su sitio web",
}
BODIES = {
    "sr": "Poštovani,\\n\\nPrimetio/la sam vaš poslovni profil na OpenStreetMap-u. Na profilu nisam pronašao/la naveden web-sajt (što ne znači da ga nemate). Bavim se izradom web-sajtova i mogu da pripremim kratak predlog za {name} ako vam je to zanimljivo.\\n\\nSrdačan pozdrav,\\n{sender}\\n\\nAko ne želite dalje poruke, odgovorite sa 'Odjava'.",
    "en": "Hello,\\n\\nI came across {name} on OpenStreetMap. I didn't see a website listed there (which doesn't mean you don't have one). I build websites for businesses and can share a short idea if useful.\\n\\nBest,\\n{sender}\\n\\nIf you'd prefer no further messages, please reply 'Unsubscribe'.",
    "de": "Guten Tag,\\n\\nich bin auf {name} bei OpenStreetMap aufmerksam geworden. Dort war keine Website eingetragen (das bedeutet nicht, dass Sie keine haben). Ich erstelle Websites für Unternehmen und kann Ihnen bei Interesse eine kurze Idee schicken.\\n\\nViele Grüße\\n{sender}\\n\\nFalls Sie keine weiteren Nachrichten wünschen, antworten Sie bitte mit 'Abmelden'.",
    "fr": "Bonjour,\\n\\nJ'ai découvert {name} sur OpenStreetMap. Aucun site web n'y était indiqué (cela ne signifie pas que vous n'en avez pas). Je crée des sites web pour les entreprises et peux vous proposer une idée si cela vous intéresse.\\n\\nCordialement,\\n{sender}\\n\\nPour ne plus être contacté, répondez 'Désinscription'.",
}
def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect(path):
    db = sqlite3.connect(path)
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript(SCHEMA)
    return db


def save_search(db, country, city, category, *, scanner=None):
    """Save results preserving contact status; scanner can be a deep-scan callback."""
    rows = list((scanner or scan)(country, city, category))
    with db:
        for row in rows:
            db.execute("""
              INSERT INTO global_leads
              (osm_id,name,country,city,category,address,phone,email,website,
               osm_url,language,website_status,updated_at)
              VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
              ON CONFLICT(osm_id) DO UPDATE SET
                name=excluded.name,country=excluded.country,city=excluded.city,
                category=excluded.category,address=excluded.address,
                phone=excluded.phone,email=excluded.email,website=excluded.website,
                osm_url=excluded.osm_url,language=excluded.language,
                website_status=excluded.website_status,updated_at=excluded.updated_at
              """, (*row, now()))
    return len(rows)


def parse_cities(value, category):
    cities = {}
    for piece in value.split(","):
        if piece.strip():
            city = validate(piece, category)
            cities.setdefault(city.casefold(), city)
    if not 1 <= len(cities) <= 10:
        raise ValueError("Unesi od 1 do 10 gradova odvojenih zarezom.")
    return tuple(cities.values())


def list_leads(db, *, search=None, prospects_only=False, contacts_only=False):
    """Return saved leads, prioritizing firms with a contact and no listed site."""
    conditions = [
        "(NOT ? OR (l.website_status = 'not_listed_in_osm' AND l.do_not_contact = 0))",
        "(NOT ? OR trim(l.email) <> '' OR trim(l.phone) <> '')",
    ]
    params = [prospects_only, contacts_only]
    if search is not None:
        country, cities, category = search
        placeholders = ", ".join("?" for _ in cities)
        conditions.append(f"(l.country = ? AND l.category = ? AND l.city COLLATE NOCASE IN ({placeholders}))")
        params.extend((country, category, *cities))
    where = " AND ".join(conditions)
    return db.execute(f"""
        SELECT l.osm_id, l.name, l.country, l.city, l.category, l.email,
               l.website_status, l.contact_permission, l.do_not_contact,
               COALESCE(d.status, ''), l.phone, l.website, l.osm_url
        FROM global_leads l
        LEFT JOIN outreach_drafts d USING (osm_id)
        WHERE {where}
        ORDER BY l.do_not_contact,
                 l.website_status <> 'not_listed_in_osm',
                 trim(l.email) = '' AND trim(l.phone) = '',
                 l.updated_at DESC, l.name COLLATE NOCASE, l.osm_id
        LIMIT 2000
    """, params).fetchall()


def write_leads_csv(output, rows):
    writer = csv.writer(output)
    writer.writerow(("Firma", "Država", "Grad", "Delatnost", "Telefon", "Email",
                     "Sajt", "Sajt u OSM-u", "OpenStreetMap", "Dozvola za kontakt"))
    for _, name, country, city, category, email, site, permission, blocked, _, phone, website, osm_url in rows:
        writer.writerow(csv_safe(value) for value in (
            name, country, city, category, phone, email, website,
            "Nije naveden" if site == "not_listed_in_osm" else "Naveden", osm_url,
            "Ne kontaktirati" if blocked else "Proverena" if permission == "verified" else "Nije proverena",
        ))


def make_draft(db, osm_id, sender):
    lead = db.execute("""
      SELECT name, language, website_status, do_not_contact
      FROM global_leads WHERE osm_id=?""", (osm_id,)).fetchone()
    if lead is None:
        raise ValueError("Unknown lead ID")
    name, language, website_status, blocked = lead
    if blocked:
        raise ValueError("Lead is marked do-not-contact")
    if website_status != "not_listed_in_osm":
        raise ValueError("This template is for leads without a listed website only")
    language = language if language in BODIES else "en"
    if not sender.strip():
        raise ValueError("Sender cannot be empty")
    # Escape braces in business names to prevent template substitution confusion.
    body = BODIES[language].replace("{name}", name).replace("{sender}", sender.strip()).replace("\\n", "\n")
    with db:
        db.execute("""
          INSERT INTO outreach_drafts(osm_id,subject,body,status,updated_at)
          VALUES (?,?,?,'draft',?)
          ON CONFLICT(osm_id) DO UPDATE SET
            subject=excluded.subject,body=excluded.body,status='draft',
            updated_at=excluded.updated_at
        """, (osm_id, SUBJECTS[language], body, now()))


def approve(db, osm_id):
    lead = db.execute("""
       SELECT email,contact_permission,do_not_contact
       FROM global_leads WHERE osm_id=?""", (osm_id,)).fetchone()
    if lead is None or not lead[0] or lead[2] or lead[1] != "verified":
        raise ValueError("An email, verified permission and no opt-out are required")
    with db:
        updated = db.execute("""
          UPDATE outreach_drafts SET status='approved',updated_at=?
          WHERE osm_id=? AND status='draft'""", (now(), osm_id))
    if updated.rowcount != 1:
        raise ValueError("Create a draft before approving")


def csv_safe(value):
    value = str(value or "")
    return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) else value


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--db", default=str(Path.home() / "leadfinder-global.sqlite3"))
    sub = parser.add_subparsers(dest="command", required=True)
    search = sub.add_parser("scan")
    search.add_argument("--country", required=True, help="ISO-3166-1 alpha-2 code, e.g. GB")
    search.add_argument("--city", required=True)
    search.add_argument("--category", required=True, choices=sorted(CATEGORIES))
    listing = sub.add_parser("list")
    listing.add_argument("--status", choices=("listed", "not_listed_in_osm"))
    draft = sub.add_parser("draft")
    draft.add_argument("--id", required=True)
    draft.add_argument("--sender", required=True)
    approval = sub.add_parser("approve")
    approval.add_argument("--id", required=True)
    permission = sub.add_parser("permission")
    permission.add_argument("--id", required=True)
    permission.add_argument("--verified", action="store_true", help="You have independently confirmed a lawful basis for contact")
    optout = sub.add_parser("opt-out")
    optout.add_argument("--id", required=True)
    export = sub.add_parser("export-drafts")
    export.add_argument("path")
    args = parser.parse_args()
    with closing(connect(args.db)) as db:
        if args.command == "scan":
            print(f"Found {save_search(db, valid_country(args.country), args.city, args.category)} OSM businesses")
        elif args.command == "list":
            query = "SELECT osm_id,name,country,city,email,website_status FROM global_leads"
            params = ()
            if args.status:
                query += " WHERE website_status=?"
                params = (args.status,)
            for row in db.execute(query + " ORDER BY country,city,name", params):
                print(" | ".join(str(x) for x in row))
        elif args.command == "draft":
            make_draft(db, args.id, args.sender)
            print("Draft saved. No email was sent.")
        elif args.command == "approve":
            approve(db, args.id)
            print("Draft approved for export. No email was sent.")
        elif args.command == "permission":
            if not args.verified:
                parser.error("Only --verified is supported; verify the legal basis before setting permission.")
            with db:
                updated = db.execute("UPDATE global_leads SET contact_permission='verified' WHERE osm_id=?", (args.id,))
            if not updated.rowcount:
                parser.error("Unknown lead ID")
        elif args.command == "opt-out":
            with db:
                db.execute("UPDATE global_leads SET do_not_contact=1 WHERE osm_id=?", (args.id,))
                db.execute("UPDATE outreach_drafts SET status='blocked' WHERE osm_id=?", (args.id,))
            print("Lead blocked from outreach.")
        elif args.command == "export-drafts":
            with open(args.path, "w", encoding="utf-8-sig", newline="") as output:
                writer = csv.writer(output)
                writer.writerow(("osm_id", "company", "email", "subject", "body", "status"))
                for row in db.execute("""
                    SELECT d.osm_id,l.name,l.email,d.subject,d.body,d.status
                    FROM outreach_drafts d JOIN global_leads l USING(osm_id)
                    WHERE l.do_not_contact=0 ORDER BY d.updated_at DESC"""):
                    writer.writerow([csv_safe(x) for x in row])
            print("Drafts exported. No email was sent.")


if __name__ == "__main__":
    main()
