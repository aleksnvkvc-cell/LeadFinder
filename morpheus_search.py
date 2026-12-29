"""Morpheus search engine: bounded deep discovery and deterministic lead scoring.

Uses the existing OpenStreetMap backend; no scraping or inferred email addresses.
Deep mode searches a small tiled area for adjacent OSM tags with fewer truncation
risks, using at most four sequential Overpass requests per city. This is for
occasional manual use only; public APIs are not bulk prospecting infrastructure.
"""
import time

import global_search as osm
from business_activity import potentially_operating

# Additional *actual OSM tags*, not arbitrary text keywords.
TAG_VARIANTS = {
    "dentist": (("amenity", "dentist"), ("healthcare", "dentist")),
    "stomatolog": (("amenity", "dentist"), ("healthcare", "dentist")),
    "hairdresser": (("shop", "hairdresser"),),
    "restaurant": (("amenity", "restaurant"),),
    "beauty": (("shop", "beauty"), ("shop", "cosmetics")),
    "car_repair": (("shop", "car_repair"),),
    "carpenter": (("craft", "carpenter"),),
    "bakery": (("shop", "bakery"),),
    "plumber": (("craft", "plumber"),),
    "electrician": (("craft", "electrician"),),
    "stadium": (("leisure", "stadium"),),
    "tapetar": (("craft", "upholsterer"),),
    "izrada_reklama": (("craft", "signmaker"),),
    "kamenorezac": (("craft", "stonemason"),),
    "staklorezac": (("craft", "glaziery"), ("shop", "glaziery")),
    "alu_pvc_stolarija": (("craft", "window_construction"),),
    "metalne_konstrukcije": (("craft", "metal_construction"),),
    "keramicar": (("craft", "tiler"),),
    "fotograf": (("craft", "photographer"),),
    "casovnicar": (("craft", "clockmaker"),),
    "knjigovezac": (("craft", "bookbinder"),),
    "izrada_skela": (("craft", "scaffolder"),),
    "izrada_namestaja": (("craft", "joiner"),),
    "slusni_aparati": (("shop", "hearing_aids"),),
    "medicinska_oprema": (("shop", "medical_supply"),),
}
MAX_DEEP_TILES = 4


def priority_score(row):
    """Heuristic from OSM fields, not verified website quality or lead intent.

    Returns score 0..100 and an explanation.
    """
    if len(row) < 12:
        raise ValueError("Invalid lead record")
    reasons = []
    score = 0
    if row[11] == "not_listed_in_osm":
        score += 45
        reasons.append("Sajt nije naveden u OSM-u (+45)")
    if row[7].strip():
        score += 30
        reasons.append("Email je naveden (+30)")
    if row[6].strip():
        score += 20
        reasons.append("Telefon je naveden (+20)")
    if row[5].strip():
        score += 5
        reasons.append("Adresa je navedena (+5)")
    return min(score, 100), "; ".join(reasons) or "Nema dodatnih signala"


def score_saved_row(row):
    """Score a row returned from list_leads(), without database schema changes."""
    # 0:id 1:name 2:country 3:city 4:category 5:email
    # 6:website_status 7:permission 8:blocked 9:draft
    # 10:phone 11:website 12:osm_url
    if row[8]:
        return 0, "Ne kontaktirati"
    score = 0
    reasons = []
    if row[6] == "not_listed_in_osm":
        score += 45
        reasons.append("Bez URL-a u OSM-u")
    if row[5]:
        score += 30
        reasons.append("Email")
    if row[10]:
        score += 20
        reasons.append("Telefon")
    if row[7] == "verified":
        score += 5
        reasons.append("Osnov proverен")
    return min(score, 100), ", ".join(reasons) or "Malo podataka"


def tile_bounds(bbox, margin=0.08):
    """Four compact tiles, 8% bounded extension to cover nearby districts."""
    south, west, north, east = bbox
    height, width = north - south, east - west
    south = max(-90.0, south - height * margin)
    north = min(90.0, north + height * margin)
    west = max(-180.0, west - width * margin)
    east = min(180.0, east + width * margin)
    mid_lat, mid_lon = (south + north) / 2, (west + east) / 2
    return (
        (south, west, mid_lat, mid_lon),
        (south, mid_lon, mid_lat, east),
        (mid_lat, west, north, mid_lon),
        (mid_lat, mid_lon, north, east),
    )


def build_deep_query(category, bbox):
    if category not in osm.CATEGORIES:
        raise ValueError("Nepoznata delatnost")
    tags = TAG_VARIANTS.get(category, (osm.CATEGORIES[category],))
    south, west, north, east = bbox
    if not (-90 <= south < north <= 90 and -180 <= west < east <= 180):
        raise ValueError("Neispravna oblast")
    bounds = ",".join(f"{x:.6f}" for x in bbox)
    filters = "\n".join(
        f'  nwr["{key}"="{value}"]["name"]({bounds});' for key, value in tags
    )
    return f"[out:json][timeout:35];\n(\n{filters}\n);\nout center 1000;\n"


def _row(item, country, city, category):
    if not potentially_operating(item):
        return None
    tags = item.get("tags") or {}
    name = (tags.get("name") or "").strip()
    if not name or item.get("type") not in ("node", "way", "relation"):
        return None
    osm_id = f'{item["type"]}/{item["id"]}'
    website = (tags.get("website") or tags.get("contact:website")
               or tags.get("url") or "").strip()
    return (
        osm_id, name, country, city, category,
        " ".join(filter(None, (tags.get("addr:street"), tags.get("addr:housenumber")))),
        tags.get("contact:phone") or tags.get("phone") or "",
        tags.get("contact:email") or tags.get("email") or "",
        website, f"https://www.openstreetmap.org/{osm_id}",
        osm.LANGUAGES.get(country, "en"),
        "listed" if website else "not_listed_in_osm",
    )


def scan(country, city, category, *, mode="normal"):
    """Yield OSM result tuples compatible with global_search.scan."""
    if mode not in ("normal", "deep"):
        raise ValueError("Nepoznat režim pretrage")
    if mode == "normal":
        yield from osm.scan(country, city, category)
        return
    country = osm.valid_country(country)
    city = osm.validate(city, category)
    bbox = osm.geocode_city(country, city)
    seen = set()
    for i, tile in enumerate(tile_bounds(bbox)):
        # Sequential calls, intentionally rate limited; no concurrent flooding.
        if i:
            time.sleep(1.0)
        results = osm._download(build_deep_query(category, tile))
        for item in results:
            row = _row(item, country, city, category)
            if row and row[0] not in seen:
                seen.add(row[0])
                yield row
