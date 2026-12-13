from shapely.geometry import Point
from layers.utils import load_boundary, load_cache

CACHE_PATH = "data/amenities.json"
BBOX = "(52.5165,13.3110,52.5420,13.3720)"

# Dashboard Material palette. Assignments are arbitrary except that the two
# health types stay adjacent (blue/cyan) and the two retail types stay adjacent
# (purple/deep purple), so related categories read as related.
AMENITY_STYLE = {
    "school":       {"colour": "#C0504D", "label": "Schule"},
    "kindergarten": {"colour": "#FB8C00", "label": "Kita"},
    "pharmacy":     {"colour": "#43A047", "label": "Apotheke"},
    "doctors":      {"colour": "#039BE5", "label": "Arzt"},
    "clinic":       {"colour": "#00ACC1", "label": "Klinik"},
    "supermarket":  {"colour": "#8E24AA", "label": "Supermarkt"},
    "convenience":  {"colour": "#5E35B1", "label": "Kiosk"},
}

LEGEND = {v["label"]: v["colour"] for v in AMENITY_STYLE.values()}

def _get_coords(el):
    """Return (lat, lon) for both nodes and ways (using center)."""
    if el["type"] == "node":
        return el["lat"], el["lon"]
    if "center" in el:
        return el["center"]["lat"], el["center"]["lon"]
    return None

def fetch_amenities():
    return load_cache(CACHE_PATH)

def from_elements(elements):
    """Cache rows from the OSM elements layers.osm_extract builds (Overpass JSON shape)."""
    boundary = load_boundary()
    features = []
    seen = set()
    for el in elements:
        coords = _get_coords(el)
        if not coords:
            continue
        lat, lon = coords
        if not boundary.contains(Point(lon, lat)):
            continue
        tags = el.get("tags", {})
        amenity = tags.get("amenity") or tags.get("shop")
        if not amenity:
            continue
        # Deduplicate by name + type (ways and nodes can overlap)
        key = (amenity, tags.get("name", ""), round(lat, 4), round(lon, 4))
        if key in seen:
            continue
        seen.add(key)
        features.append({
            "lat":     lat,
            "lon":     lon,
            "amenity": amenity,
            "name":    tags.get("name", ""),
            "address": f"{tags.get('addr:street', '')} {tags.get('addr:housenumber', '')}".strip(),
        })
    return features
