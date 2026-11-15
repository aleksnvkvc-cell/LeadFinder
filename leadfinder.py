"""LeadFinder Srbija MVP. Python 3.10+, bez dodatnih paketa.

Ručna pretraga: python leadfinder.py scan Beograd frizer
Automatski:    python leadfinder.py watch Beograd frizer --hours 24
Izvoz:        python leadfinder.py export leads.csv

OpenStreetMap / Overpass. Odsustvo URL-a u OSM-u je signal za ručnu proveru.
"""
import argparse
import csv
import json
import sqlite3
import time
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

CATEGORIES = {
    "frizer": ("shop", "hairdresser"),
    "restoran": ("amenity", "restaurant"),
    "zubar": ("amenity", "dentist"),
    "autoservis": ("shop", "car_repair"),
    "pekara": ("shop", "bakery"),
    "salon": ("shop", "beauty"),
}
FIELDS = ("osm_id", "name", "city", "category", "address", "phone", "email", "osm_url")


def scan(city, category):
    key, value = CATEGORIES[category]
    name = json.dumps(city, ensure_ascii=False)
    query = f"""
    [out:json][timeout:40];
    area["ISO3166-1"="RS"]["admin_level"="2"]->.serbia;
    nwr(area.serbia)["boundary"="administrative"]["name"={name}];
    map_to_area ->.city;
    nwr(area.city)["{key}"="{value}"]["name"];
    out tags;
    """
    request = Request(
        "https://overpass-api.de/api/interpreter",
        data=urlencode({"data": query}).encode(),
        headers={"User-Agent": "LeadFinderSrbija/1.0"},
    )
    with urlopen(request, timeout=65) as response:
        result = json.load(response)
    if result.get("remark"):
        raise RuntimeError(result["remark"])
    for item in result["elements"]:
        tags = item["tags"]
        osm_id = f'{item["type"]}/{item["id"]}'
        if any(tags.get(field) for field in ("website", "contact:website", "url")):
            yield osm_id, None
            continue
        row = (
            osm_id, tags["name"], city, category,
            " ".join(filter(None, (tags.get("addr:street"), tags.get("addr:housenumber")))),
            tags.get("contact:phone") or tags.get("phone", ""),
            tags.get("contact:email") or tags.get("email", ""),
            f"https://www.openstreetmap.org/{osm_id}",
        )
        yield osm_id, row


def save_scan(db, city, category):
    candidates = list(scan(city, category))
    new = 0
    with db:
        for osm_id, row in candidates:
            if row is None:
                db.execute("DELETE FROM leads WHERE osm_id = ?", (osm_id,))
                continue
            exists = db.execute("SELECT 1 FROM leads WHERE osm_id = ?", (osm_id,)).fetchone()
            db.execute("INSERT OR REPLACE INTO leads VALUES (?, ?, ?, ?, ?, ?, ?, ?)", row)
            if not exists:
                new += 1
                print(f"{row[1]} | {row[2]} | {row[7]}", flush=True)
    print(f"Novi kandidati: {new}", flush=True)


def csv_safe(value):
    if value.startswith(("\t", "\r", "\n")) or value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--db", default="leadfinder.sqlite3")
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("scan", "watch"):
        sub = commands.add_parser(command)
        sub.add_argument("city", help="Naziv grada ili opštine kako je upisan u OSM-u")
        sub.add_argument("category", choices=CATEGORIES)
        if command == "watch":
            sub.add_argument("--hours", type=int, default=24)
    commands.add_parser("export").add_argument("path")
    args = parser.parse_args()
    if args.command == "watch" and args.hours < 1:
        parser.error("--hours mora biti najmanje 1")
    db = sqlite3.connect(args.db)
    try:
        with db:
            columns = ", ".join(f"{field} TEXT NOT NULL" for field in FIELDS[1:])
            db.execute(f"CREATE TABLE IF NOT EXISTS leads (osm_id TEXT PRIMARY KEY, {columns})")
        if args.command == "export":
            with open(args.path, "w", encoding="utf-8-sig", newline="") as output:
                writer = csv.writer(output)
                writer.writerow(FIELDS)
                for row in db.execute("SELECT * FROM leads ORDER BY city, name, osm_id"):
                    writer.writerow([csv_safe(value) for value in row])
            return 0
        while True:
            try:
                save_scan(db, args.city.strip(), args.category)
            except (URLError, TimeoutError, ValueError, RuntimeError) as error:
                print(f"Pretraga nije uspela: {error}", flush=True)
                if args.command == "scan":
                    return 1
            if args.command == "scan":
                return 0
            time.sleep(args.hours * 3600)
    except KeyboardInterrupt:
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
