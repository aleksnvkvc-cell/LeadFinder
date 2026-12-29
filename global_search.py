"""Global OpenStreetMap business lookup, without paid API keys.

Manual city geocoding: Nominatim (cached); business search: Overpass (bbox).
No website tag in OSM is not evidence the business has no website.
Public Nominatim is suitable for occasional manual lookups, not bulk prospecting.
"""
import json
import os
import re
import threading
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from business_activity import potentially_operating

COUNTRIES = {
    "RS": "Serbia", "US": "United States", "GB": "United Kingdom",
    "CA": "Canada", "AU": "Australia", "DE": "Germany",
    "AT": "Austria", "CH": "Switzerland", "FR": "France",
    "NL": "Netherlands", "IT": "Italy", "ES": "Spain",
}
LANGUAGES = {
    "RS": "sr", "US": "en", "GB": "en", "CA": "en",
    "AU": "en", "DE": "de", "AT": "de", "CH": "de",
    "FR": "fr", "NL": "nl", "IT": "it", "ES": "es",
}
CATEGORIES = {
    "stadium": ("leisure", "stadium"),
    "hairdresser": ("shop", "hairdresser"),
    "restaurant": ("amenity", "restaurant"),
    "dentist": ("amenity", "dentist"),
    "stomatolog": ("amenity", "dentist"),
    "car_repair": ("shop", "car_repair"),
    "bakery": ("shop", "bakery"),
    "beauty": ("shop", "beauty"),
    "carpenter": ("craft", "carpenter"),
    "plumber": ("craft", "plumber"),
    "electrician": ("craft", "electrician"),
    "tapetar": ("craft", "upholsterer"),
    "izrada_reklama": ("craft", "signmaker"),
    "kamenorezac": ("craft", "stonemason"),
    "staklorezac": ("craft", "glaziery"),
    "alu_pvc_stolarija": ("craft", "window_construction"),
    "metalne_konstrukcije": ("craft", "metal_construction"),
    "keramicar": ("craft", "tiler"),
    "fotograf": ("craft", "photographer"),
    "casovnicar": ("craft", "clockmaker"),
    "knjigovezac": ("craft", "bookbinder"),
    "izrada_skela": ("craft", "scaffolder"),
    "izrada_namestaja": ("craft", "joiner"),
    "slusni_aparati": ("shop", "hearing_aids"),
    "medicinska_oprema": ("shop", "medical_supply"),
}
FIELDS = ("osm_id", "name", "country", "city", "category", "address",
          "phone", "email", "website", "osm_url", "language", "website_status")
GEOCODER_URL = "https://nominatim.openstreetmap.org/search"
OVERPASS_ENDPOINTS = (
    "https://overpass.private.coffee/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass-api.de/api/interpreter",
)
CACHE_FILE = Path.home() / ".leadfinder-geocode-cache.json"
# Approximate city bounding boxes for common first-run searches; not legal city boundaries.
KNOWN_BBOXES = {
    ("RS", "beograd"): (44.66, 20.25, 44.94, 20.65),
    ("RS", "belgrade"): (44.66, 20.25, 44.94, 20.65),
    ("RS", "novi sad"): (45.17, 19.72, 45.34, 19.98),
    ("RS", "niš"): (43.23, 21.79, 43.40, 22.05),
    ("RS", "nis"): (43.23, 21.79, 43.40, 22.05),
    ("RS", "kragujevac"): (43.93, 20.78, 44.09, 21.01),
    ("GB", "london"): (51.28, -0.51, 51.69, 0.33),
    ("DE", "berlin"): (52.34, 13.09, 52.68, 13.77),
    ("US", "new york"): (40.49, -74.27, 40.92, -73.68),
}

USER_AGENT = "LeadFinderAI/0.3 (+https://github.com/aleksnvkvc-cell/LeadFinder)"
_GEOCODE_LOCK = threading.Lock()
_LAST_GEOCODE = 0.0


class SearchError(RuntimeError):
    """Human-readable search failure (not a genuine zero-result search)."""


def valid_country(value):
    country = value.upper().strip()
    if not re.fullmatch(r"[A-Z]{2}", country):
        raise ValueError("Država mora biti dvoslovni ISO kod, npr. GB ili RS.")
    return country


def validate(city, category):
    city = city.strip()
    if not city or len(city) > 120:
        raise ValueError("Unesi naziv grada (najviše 120 znakova).")
    if category not in CATEGORIES:
        raise ValueError("Nepoznata delatnost.")
    return city


def _read_cache():
    try:
        data = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def _save_cache(cache):
    try:
        CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        temp = CACHE_FILE.with_suffix(".tmp")
        temp.write_text(json.dumps(cache), encoding="utf-8")
        temp.replace(CACHE_FILE)
    except OSError:
        pass  # Cache failure must not hide search results.


def geocode_city(country, city):
    """Resolve a city bounding box once and cache it for later manual searches.

    Nominatim public endpoint limits usage to <=1 request/second.
    """
    global _LAST_GEOCODE
    country = valid_country(country)
    city = city.strip()
    key = f"{country}:{city.casefold()}"
    known = KNOWN_BBOXES.get((country, city.casefold()))
    if known:
        return known
    with _GEOCODE_LOCK:
        cache = _read_cache()
        if key in cache:
            return tuple(cache[key])
        elapsed = time.monotonic() - _LAST_GEOCODE
        if _LAST_GEOCODE and elapsed < 1.1:
            time.sleep(1.1 - elapsed)
        params = urlencode({
            "q": f"{city}, {COUNTRIES.get(country, country)}",
            "countrycodes": country.lower(),
            "format": "jsonv2",
            "addressdetails": 1,
            "limit": 5,
        })
        request = Request(
            GEOCODER_URL + "?" + params,
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        )
        _LAST_GEOCODE = time.monotonic()
        try:
            with urlopen(request, timeout=25) as response:
                places = json.load(response)
        except (HTTPError, URLError, TimeoutError, ValueError) as error:
            raise SearchError(f"Servis za pronalaženje grada nije dostupan: {error}") from error
        if not isinstance(places, list):
            raise SearchError("Servis nije vratio ispravan odgovor za lokaciju.")
        if not places:
            raise SearchError(f"Grad '{city}' nije pronađen u državi {country}. Probaj drugi naziv grada.")
        # Prioritize city or administrative boundaries over small POIs with similar names.
        places.sort(key=lambda p: (
            p.get("addresstype") not in ("city", "town", "municipality", "administrative"),
            p.get("type") not in ("administrative", "city", "town"),
        ))
        try:
            south, north, west, east = map(float, places[0]["boundingbox"])
        except (KeyError, TypeError, ValueError) as error:
            raise SearchError("Izabrani grad nema ispravne geografske granice.") from error
        if not (-90 <= south < north <= 90 and -180 <= west < east <= 180):
            raise SearchError("Geografske granice grada nisu ispravne.")
        bbox = (south, west, north, east)
        cache[key] = bbox
        _save_cache(cache)
        return bbox


def build_query(country, city, category, bbox=None):
    """Build a valid Overpass query for a real lat/lon bounding box."""
    valid_country(country)
    validate(city, category)
    if bbox is None:
        raise ValueError("Bounding box is required; call geocode_city first.")
    if len(bbox) != 4:
        raise ValueError("Invalid bounding box.")
    south, west, north, east = map(float, bbox)
    if not (-90 <= south < north <= 90 and -180 <= west < east <= 180):
        raise ValueError("Invalid bounding box coordinates.")
    key, value = CATEGORIES[category]
    bounds = ",".join(f"{coordinate:.6f}" for coordinate in bbox)
    return (
        "[out:json][timeout:35];\n"
        f'nwr["{key}"="{value}"]["name"]({bounds});\n'
        "out center 1000;\n"
    )


def _download(query):
    """Try available providers on temporary errors; report diagnostics.

    Avoid hammering rate-limited providers. Configuration for a self-hosted
    endpoint: LEADFINDER_OVERPASS_URL=https://your-server/api/interpreter
    """
    custom = os.environ.get("LEADFINDER_OVERPASS_URL", "").strip()
    endpoints = ((custom,) if custom else OVERPASS_ENDPOINTS)
    errors = []
    for endpoint in endpoints:
        request = Request(
            endpoint,
            data=urlencode({"data": query}).encode("utf-8"),
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "application/json",
                "Content-Type": "application/x-www-form-urlencoded; charset=utf-8",
            },
        )
        try:
            with urlopen(request, timeout=48) as response:
                payload = json.load(response)
            if not isinstance(payload, dict) or not isinstance(payload.get("elements"), list):
                raise ValueError("Server nije vratio ispravan JSON sa listom elemenata.")
            if payload.get("remark"):
                raise ValueError(str(payload["remark"]))
            return payload["elements"]
        except HTTPError as error:
            code = error.code
            errors.append(f"{endpoint}: HTTP {code}")
            if code in (400, 401, 403, 406, 429):
                reason = {
                    400: "neispravan upit",
                    401: "potrebna autorizacija",
                    403: "pristup odbijen",
                    406: "zahtev odbijen",
                    429: "prekoračeno ograničenje zahteva",
                }[code]
                # Do not immediately rotate servers to evade rate limiting.
                raise SearchError(
                    f"Overpass je odbio zahtev (HTTP {code}: {reason}). "
                    "Ne ponavljaj odmah pretragu. " + " | ".join(errors)
                ) from error
        except (URLError, TimeoutError, ValueError, OSError) as error:
            errors.append(f"{endpoint}: {type(error).__name__}: {error}")
    raise SearchError(
        "Pretraga trenutno nije dostupna. Proveri internet, VPN/proxy "
        "ili probaj kasnije. Detalji: " + " | ".join(errors)
    )


def scan(country, city, category):
    country = valid_country(country)
    city = validate(city, category)
    bbox = geocode_city(country, city)
    query = build_query(country, city, category, bbox)
    elements = _download(query)
    seen = set()
    for item in elements:
        if not potentially_operating(item):
            continue
        tags = item.get("tags") or {}
        name = (tags.get("name") or "").strip()
        if not name or item.get("type") not in ("node", "way", "relation"):
            continue
        osm_id = f'{item["type"]}/{item["id"]}'
        if osm_id in seen:
            continue
        seen.add(osm_id)
        website = (tags.get("website") or tags.get("contact:website") or
                   tags.get("url") or "").strip()
        yield (
            osm_id, name, country, city, category,
            " ".join(filter(None, (tags.get("addr:street"), tags.get("addr:housenumber")))),
            tags.get("contact:phone") or tags.get("phone") or "",
            tags.get("contact:email") or tags.get("email") or "",
            website,
            f"https://www.openstreetmap.org/{osm_id}",
            LANGUAGES.get(country, "en"),
            "listed" if website else "not_listed_in_osm",
        )
