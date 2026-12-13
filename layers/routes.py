import json
import os
from shapely.errors import GEOSException
from shapely.geometry import shape, LineString, MultiLineString
from layers.overpass import overpass_post
from layers.utils import load_boundary
CACHE_PATH      = "data/routes.json"
FULL_CACHE_PATH = "data/routes_full.json"
BBOX            = "(52.5165,13.3110,52.5420,13.3720)"

QUERY = f"""
[out:json][timeout:60];
(
  relation["route"="bus"]{BBOX};
  relation["route"="tram"]{BBOX};
  relation["route"="subway"]{BBOX};
  relation["route"="light_rail"]{BBOX};
);
out geom;
"""


# Mode colours are deliberately NOT part of the dashboard's Material palette:
# they carry meaning. Berlin transit maps and signage colour by mode (blue
# U-Bahn, green S-Bahn, red Tram, purple Bus), so a local reads the line type
# without consulting the legend.
#
# Values are taken from the official logo SVGs in images/ — the same assets the
# departure boards render — so a route line matches its logo exactly. They
# correspond to the BVG corporate-design RAL specification:
#   U-Bahn  Verkehrsblau    RAL 5017
#   S-Bahn  Verkehrsgrün    RAL 6024
#   Tram    Verkehrsrot     RAL 3020
#   Bus     Verkehrspurpur  RAL 4006
MODE_COLOURS = {
    "subway":     "#0664AB",  # U-Bahn-Logo-BVG.svg
    "light_rail": "#008D4F",  # S-Bahn-Logo.svg
    "tram":       "#D82020",  # Tram-Logo-BVG.svg
    "bus":        "#A5027D",  # BUS-Logo-BVG.svg
}

ROUTE_STYLE = {
    "bus":        {"colour": MODE_COLOURS["bus"],        "weight": 2, "opacity": 0.7},
    "tram":       {"colour": MODE_COLOURS["tram"],       "weight": 3, "opacity": 0.8},
    "subway":     {"colour": MODE_COLOURS["subway"],     "weight": 3, "opacity": 0.8},
    "light_rail": {"colour": MODE_COLOURS["light_rail"], "weight": 3, "opacity": 0.8},
}

LEGEND = {
    "Bus":    MODE_COLOURS["bus"],
    "Tram":   MODE_COLOURS["tram"],
    "U-Bahn": MODE_COLOURS["subway"],
    "S-Bahn": MODE_COLOURS["light_rail"],
}

def _relation_to_features(el):
    """
    Extract route line segments from a relation's member ways.
    Returns a list of GeoJSON LineString features.
    """
    tags = el.get("tags", {})
    route_type = tags.get("route", "bus")
    ref = tags.get("ref", "")
    name = tags.get("name", "")
    style = ROUTE_STYLE.get(route_type, ROUTE_STYLE["bus"])
    features = []
    for member in el.get("members", []):
        # Only use way members with route role (empty string or "route")
        if member["type"] != "way":
            continue
        if member.get("role") in ("stop", "platform", "stop_exit_only", "stop_entry_only"):
            continue
        geometry = member.get("geometry", [])
        if len(geometry) < 2:
            continue
        coords = [[g["lon"], g["lat"]] for g in geometry]
        features.append({
            "type": "Feature",
            "geometry": {"type": "LineString", "coordinates": coords},
            "properties": {
                "route":   route_type,
                "ref":     ref,
                "name":    name,
                "colour":  style["colour"],
                "weight":  style["weight"],
                "opacity": style["opacity"],
            }
        })
    return features

def _deduplicated_elements(elements):
    """Yield one element per (route, ref) pair — drops duplicate directions."""
    seen = set()
    for el in elements:
        tags = el.get("tags", {})
        key = (tags.get("route", ""), tags.get("ref", ""))
        if key in seen:
            continue
        seen.add(key)
        yield el


def fetch_routes():
    if os.path.exists(CACHE_PATH):
        with open(CACHE_PATH, encoding="utf-8") as f:
            return json.load(f)

    response = overpass_post(QUERY, timeout=60)
    response.raise_for_status()
    features = from_elements(response.json()["elements"])
    with open(CACHE_PATH, "w", encoding="utf-8") as f:
        json.dump(features, f)
    return features


def from_elements(elements):
    """Route segments clipped to Moabit, from the relations QUERY returns
    (Overpass or layers.osm_extract)."""
    boundary = load_boundary()
    features = []
    for el in _deduplicated_elements(elements):
        for feature in _relation_to_features(el):
            try:
                line = shape(feature["geometry"])
                clipped = boundary.intersection(line)
                if clipped.is_empty:
                    continue
                if isinstance(clipped, LineString):
                    geoms = [clipped]
                elif isinstance(clipped, MultiLineString):
                    geoms = list(clipped.geoms)
                else:
                    continue
                for geom in geoms:
                    coords = list(geom.coords)
                    if len(coords) < 2:
                        continue
                    f = dict(feature)
                    f["geometry"] = {"type": "LineString", "coordinates": [[c[0], c[1]] for c in coords]}
                    features.append(f)
            except (GEOSException, ValueError, TypeError, KeyError):
                # Malformed OSM geometry — skip this segment, keep the route.
                continue
    return features


def fetch_routes_full():
    if os.path.exists(FULL_CACHE_PATH):
        with open(FULL_CACHE_PATH, encoding="utf-8") as f:
            return json.load(f)

    # Reuse the same bbox query — out geom already returns full member geometry,
    # not just the bbox-intersecting portion. We just skip the shapely clip.
    response = overpass_post(QUERY, timeout=60)
    response.raise_for_status()
    features = full_from_elements(response.json()["elements"])
    with open(FULL_CACHE_PATH, "w", encoding="utf-8") as f:
        json.dump(features, f)
    return features


def full_from_elements(elements):
    """Unclipped route segments, from the relations QUERY returns."""
    features = []
    for el in _deduplicated_elements(elements):
        features.extend(_relation_to_features(el))
    return features
