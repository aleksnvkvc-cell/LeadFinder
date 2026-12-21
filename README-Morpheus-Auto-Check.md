# Morpheus — AUTO CHECK + AUTO EMAIL

Morpheus can **automatically validate the technical details of approved outreach records, compose proposal drafts and send them through configured SMTP** without opening each draft. However, it **cannot automatically establish a lawful right to send unsolicited commercial emails** based on public OSM data.

## Set up a documented opt-in list

Prepare a CSV with the following exact columns:

```csv
email,consent_source,consent_at
client@example.org,Subscription form receipt #123,2026-10-01T12:00:00+00:00
```

Each row must correspond to a **real, documented authorization covering your proposed outreach**. Do not fabricate consent entries or treat public business listings as consent.

In the Morpheus global window, click **Uvezi dozvoljene kontakte** and select this CSV. The app checks:

- email syntax and date format (ISO 8601 with timezone);
- documented authorization source and no future consent dates;
- an **exact match** with an email already in the lead database;
- no duplicate/ambiguous matching OSM records, no prior sending, no opt-out;
- missing website only as an OSM data flag, **not a verified fact**.

Matching records get prepared, approved proposals automatically; no per-lead button is needed for this verified opt-in list. Click **AUTO CHECK** for counts of eligible, missing-consent, invalid, blocked and already attempted contacts. The technical check cannot prove that consent is authentic.

## SMTP delivery

Configure the sender credentials as shown in [README-Morpheus-Auto-Email.md](README-Morpheus-Auto-Email.md), launch Morpheus with that environment, and explicitly switch on **AUTO EMAIL (approved only)**.

While the application remains open, Morpheus sends eligible drafts automatically: at most 10 attempted messages per UTC day, one-at-a-time and at least 60 seconds apart. Every attempt is recorded locally before calling SMTP. Ambiguous errors are marked for review and never automatically retried. Emails shared by multiple OSM entries cannot be mailed twice.

This is not a background Windows service: closing Morpheus stops further sends. It does not currently read inbox replies or schedule sales calls. A successful SMTP transaction only indicates provider acceptance, not actual inbox delivery.

## Security and limitations

- Never commit SMTP credentials, app passwords or opt-in customer lists to GitHub.
- Respect recipient opt-outs, provider sending policies, anti-spam rules and privacy laws.
- Automatic screening is **technical**, not legal validation or proof of business relevance.
- Do not use public Nominatim/Overpass services for unattended bulk scraping.
- No live email is transmitted by the GitHub tests.
