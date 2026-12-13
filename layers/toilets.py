"""Public toilets in Moabit, including the historic Café Achteck urinals.

Source: Senatsverwaltung für Mobilität, Verkehr, Klimaschutz und Umwelt —
Öffentliche Toiletten, WFS `toiletten` on gdi.berlin.de (all toilets run by
Wall GmbH under the Berlin toilet contract, plus partner toilets in
businesses, station toilets and others the city lists).

Precomputed into data/toilets.json (committed), so the deployed app never
queries the WFS. Regenerate with:

    python -m layers.toilets
"""
import json
import os
import time

import requests
from shapely.geometry import Point

from layers.utils import load_boundary, set_stand

CACHE_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "toilets.json")

_WFS = "https://gdi.berlin.de/services/wfs/toiletten"
_LAYER = "toiletten:toiletten"

# Drawn by app._toilet_icon in signage navy, the colour of WC signs: a "WC"
# map pin for toilets, an octagon with a men's pictogram for the Café Achteck
# urinals (men only). Dark enough to stay apart from the bright blue doctor
# dots and cycle paths.
TOILET_STYLE = {
    "toilet":  {"colour": "#1A3E8C", "label": "Toilette"},
    "achteck": {"colour": "#1A3E8C", "label": "Café Achteck"},
}

LEGEND = {v["label"]: v["colour"] for v in TOILET_STYLE.values()}

# The dataset's categories, as shown in the tooltip.
KATEGORIE_LABEL = {
    "Berliner": "Berliner Toilette",
    "Bestand im ToiV": "Berliner Toilette",
    "Pissoir": "Pissoir",
    "Kooperationstoilette": "Partnertoilette im Geschäft",
    "WC in Bahnhof": "Bahnhofstoilette",
    "Gastronomie/Einzelhandel": "In Gastronomie/Einzelhandel",
    "Öffentliches Gebäude": "In öffentlichem Gebäude",
    "WC in Gebäude": "In Gebäude",
    "Park oder autarke": "Parktoilette",
}


def _compute():
    r = requests.get(_WFS, params={
        "SERVICE": "WFS", "VERSION": "2.0.0", "REQUEST": "GetFeature",
        "TYPENAMES": _LAYER, "OUTPUTFORMAT": "application/json",
        "SRSNAME": "EPSG:4326",
    }, timeout=60)
    r.raise_for_status()
    boundary = load_boundary()
    rows = []
    for f in r.json().get("features", []):
        lon, lat = f["geometry"]["coordinates"][:2]
        if not boundary.contains(Point(lon, lat)):
            continue
        p = f["properties"]
        kind = "achteck" if (p.get("modelltyp") or "").startswith("Café Achteck") else "toilet"
        rows.append({
            "lat": round(lat, 6), "lon": round(lon, 6), "kind": kind,
            "standort": (p.get("standort") or "").replace(" , ", ", "),
            "kategorie": KATEGORIE_LABEL.get(p.get("kategorie"), p.get("kategorie") or ""),
            "betreiber": p.get("betreiber") or "",
            "hours": p.get("oeffnungszeiten") or "",
            "fee": p.get("nutzungsentgelt"),
            "barrierefrei": p.get("barrierefrei"),
            "wickeltisch": p.get("wickeltisch"),
        })
    if not rows:
        raise RuntimeError("No toilets returned for Moabit")
    return rows


def fetch_toilets():
    if os.path.exists(CACHE_PATH):
        with open(CACHE_PATH, encoding="utf-8") as f:
            return json.load(f)
    return _compute()


def precompute():
    rows = _compute()
    with open(CACHE_PATH, "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)
    by_kind = {k: sum(r["kind"] == k for r in rows) for k in TOILET_STYLE}
    set_stand("toilets", time.strftime("%Y-%m-%d"))
    print(f"Wrote {CACHE_PATH}: {len(rows)} toilets {by_kind}")


if __name__ == "__main__":
    precompute()
