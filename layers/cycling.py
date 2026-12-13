from layers.utils import load_cache
CACHE_PATH = "data/cycle_lanes.json"
BBOX = "(52.5165,13.3110,52.5420,13.3720)"

# Dashboard Material palette. "other" is deliberately NOT purple: bus routes are
# BVG purple (#A5027D) and the two layers are commonly shown together. Pink is
# adjacent in hue but 37 points lighter, so the two stay easy to tell apart on
# the dark basemap.
_LANE_COLOURS = {
    "dedicated": "#039BE5",  # blue   — dedicated cycle path
    "lane":      "#FECB52",  # yellow — painted lane
    "other":     "#FF6692",  # pink   — everything else
}

LEGEND = {
    "Fahrradweg":      _LANE_COLOURS["dedicated"],
    "Radfahrstreifen": _LANE_COLOURS["lane"],
    "Sonstige":        _LANE_COLOURS["other"],
}

def lane_style(tags):
    if tags.get("highway", "") == "cycleway":
        return _LANE_COLOURS["dedicated"]
    if "lane" in tags.get("cycleway", ""):
        return _LANE_COLOURS["lane"]
    return _LANE_COLOURS["other"]

def fetch_cycle_lanes():
    # Raw OSM way elements (Overpass JSON shape), built by layers.osm_extract.
    return load_cache(CACHE_PATH)
