"""Global OSM search extension for LeadFinder (Python standard library only).

Searches businesses using named cities and country ISO codes through Overpass.
No website tag means 'website not listed in OSM', never proof of no website.
"""
import json
import re
from urllib.parse import urlencode
from urllib.request import Request, urlopen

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
    "hairdresser": ("shop", "hairdresser"),
    "restaurant": ("amenity", "restaurant"),
    "dentist": ("amenity", "dentist"),
    "car_repair": ("shop", "car_repair"),
    "bakery": ("shop", "bakery"),
    "beauty": ("shop", "beauty"),
    "carpenter": ("craft", "carpenter"),
    "plumber": ("craft", "plumber"),
    "electrician": ("craft", "electrician"),
}
ENDPOINT = "https://overpass-api.de/api/interpreter"
FIELDS = ("osm_id", "name", "country", "city", "category", "address",
          "phone", "email", "website", "osm_url", "language", "website_status")


def valid_country(value):
    country = value.upper().strip()
    if not re.fullmatch(r"[A-Z]{2}", country):
        raise ValueError("Country must be a two-letter ISO 3166-1 code")
    return country


def build_query(country, city, category):
    country = valid_country(country)
    city = city.strip()
    if not city or len(city) > 120:
        raise ValueError("Enter a city name (up to 120 characters)")
    if category not in CATEGORIES:
        raise ValueError("Unknown category")
    key, value = CATEGORIES[category]
    # JSON string quoting prevents injecting Overpass query syntax.
    name = json.dumps(city, ensure_ascii=False)
    iso = json.dumps(country)
    return f"""
    [out:json][timeout:40];
    area["ISO3166-1"={iso}]["admin_level"="2"]->.country;
    nwr(area.country)["boundary"="administrative"]["name"={name}];
    map_to_area ->.city;
    nwr(area.city)["{key}"="{value}"]["name"];
    out center tags;
    """


def scan(country, city, category):
    country = valid_country(country)
    query = build_query(country, city, category)
    request = Request(
        ENDPOINT,
        data=urlencode({"data": query}).encode(),
        headers={"User-Agent": "LeadFinderAI/0.2 (OpenStreetMap lead research)"},
    )
    with urlopen(request, timeout=65) as response:
        payload = json.load(response)
    if payload.get("remark"):
        raise RuntimeError(payload["remark"])
    for item in payload.get("elements", []):
        tags = item.get("tags", {})
        name = tags.get("name", "").strip()
        if not name:
            continue
        osm_id = f'{item["type"]}/{item["id"]}'
        website = (tags.get("website") or tags.get("contact:website") or
                   tags.get("url") or "").strip()
        yield (
            osm_id, name, country, city.strip(), category,
            " ".join(filter(None, (tags.get("addr:street"), tags.get("addr:housenumber")))),
            tags.get("contact:phone") or tags.get("phone") or "",
            tags.get("contact:email") or tags.get("email") or "",
            website,
            f"https://www.openstreetmap.org/{osm_id}",
            LANGUAGES.get(country, "en"),
            "listed" if website else "not_listed_in_osm",
        )
