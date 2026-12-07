# LeadFinder AI — global search (preview)

This branch extends the existing Python/Windows LeadFinder without replacing the original Serbian CLI and GUI.

## Requirements
- Python 3.10+ (standard library only).
- Network access to the public OpenStreetMap Overpass API for searches.
- The public endpoint has rate limits and is not intended for aggressive batch crawling.

## Search worldwide

```powershell
python leadfinder_global.py scan --country GB --city London --category dentist
python leadfinder_global.py scan --country DE --city Berlin --category hairdresser
python leadfinder_global.py list --status not_listed_in_osm
```

The country parameter accepts a two-letter ISO code. Results depend on the availability and local tagging of OpenStreetMap data, and not every administrative boundary will resolve. OSM has no website listed != the company has no website. The new global data is kept in `~/leadfinder-global.sqlite3`, separate from the original application's database.

Supported initial categories: `hairdresser`, `restaurant`, `dentist`, `car_repair`, `bakery`, `beauty`, `carpenter`, `plumber`, `electrician`.

## Outreach preparation

```powershell
python leadfinder_global.py list --status not_listed_in_osm
python leadfinder_global.py draft --id node/12345 --sender "My Web Studio"
python leadfinder_global.py export-drafts proposals.csv
```

Replace `node/12345` with an actual `osm_id` from the list. This prepares language-aware proposal drafts without sending email.

Before approval, independently review the company, check whether it already has a website, and verify the lawful basis for contacting that address under the laws applicable to the recipient's location. Mark verified only if you have done those checks:

```powershell
python leadfinder_global.py permission --id node/12345 --verified
python leadfinder_global.py approve --id node/12345
python leadfinder_global.py opt-out --id node/12345
```

`approve` requires a nonempty business email and the verification flag. `opt-out` blocks future approval and exports. There is **no autonomous email sending**, Gmail sync, or reply monitoring in this version. These must be implemented separately with authorization, deduplication, throttling, audit logs and unsubscribe handling. Approved status is not equivalent to delivery.

The draft language is inferred from the country; multilingual countries and individual language preferences require manual review. Templates cover Serbian, English, German and French; other locales fall back to English. Draft text does **not** claim the recipient lacks a website.

## Privacy & data handling
Only retain data needed for the intended work, secure local SQLite files, and review retention and suppression requirements. Do not treat publicly listed contact information as automatic consent to receive marketing.

## Existing Windows application
`leadfinder_gui.py`, `leadfinder.py`, and `build-windows.ps1` remain unchanged on this branch. Global functionality currently runs through a separate CLI; it is not yet integrated into the Windows graphical interface.

## Run tests
```powershell
python -m unittest discover -s tests -v
```

## Windows GUI — global research and proposals

Run the existing interface:

```powershell
python leadfinder_gui.py
```

Use the **Globalna pretraga / AI ponude** button at the top. The new window lets you choose a country, city, and industry, review business details, generate a language-aware draft, record a manually checked contact basis, approve drafts, mark companies as *Ne kontaktirati*, and export approved drafts to CSV.

You can also launch the global-only window with `python leadfinder_global_gui.py`.

Note: the new interface is a local Windows/Tkinter GUI, **not** a hosted web application. Searches require an active internet connection. Existing Serbia-only search is unchanged. Global records use a separate SQLite database.

The GUI never sends emails. The permission checkbox records *your own verification*, not an automatic legal assessment. Export includes only verified, approved and not-blocked records. The 10-email-per-day limit discussed for future sending is **not implemented** because sending itself is not implemented.

## Search fix: November 2026

Older builds relied on finding a perfect OSM administrative boundary relation for the entered city. This caused valid cities to yield zero candidates. Current searches now:
1. Resolve an interactive city query with OpenStreetMap Nominatim and cache the city bounding box on disk.
2. Search named businesses within that bounding box using Overpass. Includes both websites-listed and websites-not-listed cases in the global window.
3. Try a second Overpass server on temporary failure and report a clear error when servers are unavailable.
4. Use this shared engine in both the Serbian window and the global window.

**Test:** `python -m unittest discover -s tests -v`, then open `python leadfinder_gui.py`, click **Globalna pretraga / AI ponude**, and try GB / London / dentist or RS / Beograd / hairdresser.

Use `python leadfinder_global.py scan --country GB --city London --category dentist` to inspect network errors in the terminal.

This is a **manual, low-volume prototype**. Public Nominatim limits users to at most one request per second, requires identifying requests and caching, and prohibits bulk/systematic city geocoding. Do not schedule large worldwide scans against public Nominatim/Overpass. For commercial scaling, use properly licensed data services or self-hosted infrastructure. A bbox may include businesses outside the administrative city, and OSM coverage varies by location.

## Check for Updates (Windows EXE)

Both LeadFinder windows now include **Check for Updates**. The executable embeds its build commit during PyInstaller packaging. The feature compares that commit to the newest **successful** `Windows EXE` GitHub Actions run.

The repository is currently **private**:
- Without `LEADFINDER_GITHUB_TOKEN`, the button opens the Windows EXE GitHub Actions page for manual checking after asking permission. This does not falsely claim to have checked online.
- For automatic version comparison, configure a fine-grained GitHub token with minimal read-only access to the repository and Actions metadata in the environment variable `LEADFINDER_GITHUB_TOKEN`. Never place a token in source code or distribute it in a packaged EXE.
- An available new build opens the GitHub Actions run so the user can download its artifact. The program **does not silently install** or run downloaded executables.
- Update checking compares successful build commits; it is not a semantic-version release manager.

## Additional category

**Stomatolog** is available in both the Serbian and global categories. It uses the existing OSM mapping `amenity=dentist`, the same as the pre-existing `zubar` and `dentist` categories. Not all dental offices are mapped in OpenStreetMap.
