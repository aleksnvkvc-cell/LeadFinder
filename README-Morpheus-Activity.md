# Morpheus — filtering out explicitly closed businesses

All newly fetched OSM businesses in both **Normal Scan** and **Deep Scan** are checked before they enter the result list. Candidates with explicit tags indicating closure, abandonment, demolition, removal, vacancy, disuse, or future opening are excluded.

Examples: `disused:shop`, `abandoned:amenity`, `was:amenity`, `status=closed`, `shop=vacant`, `closed=yes`, or an ISO `end_date` in the past.

**Critical limitation:** OpenStreetMap data cannot verify that a remaining business is actually operating now. A company with no closure tag is only a *candidate*; the UI states that activity is **not independently confirmed**. Opening hours that say a business is closed at night are not grounds for permanent exclusion.

Filtering applies to **newly fetched search results**, not a retrospective audit of every older lead stored in SQLite. Previously saved records and communication permissions are preserved; re-searching the relevant city and niche improves the relevance of newly fetched results. This is not a Google Maps live-open/closed integration, business registry check, or proof of financial/legal status.

Existing requirements for lawful email contact, opt-outs and SMTP sending limits are unchanged.

## Tests

```powershell
python -m unittest discover -s tests -v
python -m compileall -q .
```
