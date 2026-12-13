from shapely.geometry import shape
from layers.utils import load_boundary, load_cache

CACHE_PATH = "data/greenspaces.json"
BBOX = "(52.5165,13.3110,52.5420,13.3720)"

# Dashboard Material palette. The three vegetated types stay in the green family
# (park → garden → grass, darkest to lightest); the built types take contrasting
# hues so they read as different in kind, not merely a different shade of green.
_GREEN_COLOURS = {
    "park":               "#43A047",
    "garden":             "#7CB342",
    "grass":              "#B6E880",
    "recreation_ground":  "#FB8C00",
    "playground":         "#FFB300",
    "sports_centre":      "#039BE5",
}

_FILL_OPACITY = {
    "park": 0.4, "garden": 0.4, "grass": 0.3,
    "recreation_ground": 0.3, "playground": 0.4, "sports_centre": 0.3,
}
_WEIGHT = {"grass": 0.5}

FEATURE_STYLE = {
    key: {
        "color":       colour,
        "fillColor":   colour,
        "fillOpacity": _FILL_OPACITY[key],
        "weight":      _WEIGHT.get(key, 1),
    }
    for key, colour in _GREEN_COLOURS.items()
}

# German display label per OSM feature type, for the legend and the map tooltip
# (the cached features carry the raw OSM value, e.g. "recreation_ground").
TYPE_LABELS = {
    "park":               "Park",
    "garden":             "Garten",
    "grass":              "Rasenfläche",
    "recreation_ground":  "Freizeitgelände",
    "playground":         "Spielplatz",
    "sports_centre":      "Sportstätte",
}

LEGEND = {TYPE_LABELS[key]: colour for key, colour in _GREEN_COLOURS.items()}

def _way_to_geojson(el):
    """Convert a way element with geometry (Overpass JSON shape) to a GeoJSON feature."""
    coords = [[n["lon"], n["lat"]] for n in el.get("geometry", [])]
    if len(coords) < 3:
        return None
    tags = el.get("tags", {})
    return {
        "type": "Feature",
        "geometry": {"type": "Polygon", "coordinates": [coords]},
        "properties": {
            "name":     tags.get("name", ""),
            "type":     tags.get("leisure") or tags.get("landuse", ""),
        }
    }

def fetch_greenspaces():
    return load_cache(CACHE_PATH)


def from_elements(elements):
    """Cache features from the OSM elements layers.osm_extract builds (Overpass JSON shape)."""
    boundary = load_boundary()
    features = []
    for el in elements:
        feature = _way_to_geojson(el)
        if not feature:
            continue
        # Keep if centroid is within Moabit boundary
        try:
            centroid = shape(feature["geometry"]).centroid
            if boundary.contains(centroid):
                features.append(feature)
        except Exception:
            continue
    return features
