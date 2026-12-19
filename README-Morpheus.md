# MORPHEUS v2 — Global Business Intelligence

Morpheus is a desktop lead research application built on LeadFinder's existing OSM/SQLite architecture. It has a black and phosphor-green terminal interface and a new **M** taskbar icon.

## Windows

Download the **Morpheus-Windows** artifact from the successful **Morpheus Windows EXE** GitHub Actions run for branch `feature/morpheus-v2`. Extract its ZIP and launch `Morpheus.exe`. Python is not needed on the target Windows computer.

To run from source:

```powershell
python leadfinder_global_gui.py
```

To build locally on Windows:

```powershell
./build-windows.ps1
```

## Search

1. Choose country, one or more comma-separated cities, and a niche.
2. Select **Normal** or **Deep** mode, then **INITIATE SCAN**.
3. Sort the grid by **Score** (higher means more useful OSM contact signals).
4. Narrow by missing OSM website and available contact information.
5. Export found leads, or review an outreach draft before authorizing it.

**Normal** mode uses the existing Overpass query; **Deep** mode makes four sequential geographic subqueries per city over a slightly extended bounding box. For dental practices, Deep also searches `healthcare=dentist` in addition to `amenity=dentist`. Deep is slower and remains subject to API limits and incomplete mapping. A business listed without a website tag *may still have its own website*. Morpheus does not determine actual website quality or collect email addresses from arbitrary websites.

Score is a transparent heuristic based only on website listing, available contact details and manually verified review status, not predictive AI or externally audited lead quality. The score never overrides the do-not-contact flag.

**Public OSM/Nominatim/Overpass are for occasional manual research, not unlimited automated/bulk prospecting.** For scalable commercial discovery, use a licensed provider or self-hosted infrastructure. Always independently verify contact rights and marketing compliance.

## Existing functionality

Morpheus retains the prior SQLite lead records, CSV exports, outreach drafts, approval gating, manual website previews, search-history view and update checking. It does not send bulk email. The legacy `leadfinder_gui.py` entrypoint remains in the repository for backwards compatibility.

## CI

```powershell
python -m unittest discover -s tests -v
python -m compileall -q .
```

Build source: `.github/workflows/windows-exe.yml`; artifact: `Morpheus-Windows`.

Version-checking for this private GitHub repository requires an authorized, user-supplied token for direct API comparison; without it, the app links to GitHub Actions for manual checking. Never embed tokens inside the distributed executable.
