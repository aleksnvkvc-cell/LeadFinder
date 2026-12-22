"""Conservative OpenStreetMap business lifecycle screening.

An OSM listing is NOT proof that a business operates today. This module only
identifies explicit negative lifecycle signals to exclude those candidates
from new scans; missing flags must never be interpreted as verified activity.
"""
from datetime import date

INACTIVE_PREFIXES = (
    "disused:", "abandoned:", "was:", "demolished:", "razed:",
    "removed:", "historic:", "proposed:", "construction:",
)
INACTIVE_VALUES = {
    "closed", "permanently_closed", "permanently closed",
    "inactive", "defunct", "disused", "abandoned",
    "demolished", "razed", "removed", "vacant", "proposed",
    "under_construction", "under construction",
}
INACTIVE_YES_KEYS = {
    "disused", "abandoned", "demolished", "razed", "removed",
    "vacant", "closed", "discontinued",
}
STATUS_KEYS = ("status", "operational_status", "business_status", "lifecycle")


def activity_assessment(tags, *, today=None):
    """Return (candidate_allowed, explanation).

    False means there is explicit inactive/closed evidence in OSM.
    True means only 'not known to be inactive' and is NOT verification.
    """
    if not isinstance(tags, dict):
        return True, "Aktivnost nije potvrđena (nema OSM oznaka)"
    lowered = {
        str(k).strip().casefold(): str(v).strip().casefold()
        for k, v in tags.items()
        if v is not None
    }
    for key, value in lowered.items():
        if key.startswith(INACTIVE_PREFIXES) and value not in ("", "no", "false"):
            return False, f"OSM oznaka prethodne/ugašene delatnosti: {key}"
    for key in INACTIVE_YES_KEYS:
        if lowered.get(key) in ("yes", "true", "1"):
            return False, f"OSM označava firmu kao neaktivnu: {key}"
    for key in STATUS_KEYS:
        if lowered.get(key) in INACTIVE_VALUES:
            return False, f"OSM status firme: {key}={lowered[key]}"
    if lowered.get("shop") == "vacant":
        return False, "OSM označava prazan poslovni prostor"
    if lowered.get("opening_hours") in ("closed", "off"):
        return False, "OSM označava trajno zatvaranje radnog vremena"
    # ISO start/end dates only; vague strings are not reliable closure evidence.
    today = today or date.today()
    for key, is_start in (("opening_date", True), ("start_date", True), ("end_date", False)):
        value = lowered.get(key, "")
        try:
            parsed = date.fromisoformat(value) if value else None
        except ValueError:
            parsed = None
        if parsed and ((is_start and parsed > today) or (not is_start and parsed < today)):
            return False, f"OSM datum nije u skladu sa trenutnim radom: {key}"
    return True, "Nema OSM oznake zatvaranja; aktivnost nije nezavisno potvrđena"


def potentially_operating(item, *, today=None):
    """Return True unless explicit evidence says inactive."""
    return activity_assessment((item or {}).get("tags"), today=today)[0]
