import json
import os
from shapely.geometry import shape


def load_boundary(path="data/moabit_boundary.geojson"):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    return shape(data["geometry"] if data.get("type") == "Feature" else data)


def load_cache(path, rebuild="python -m layers.osm_extract --force"):
    """Read a committed JSON cache; the app never rebuilds these itself."""
    if not os.path.exists(path):
        raise FileNotFoundError(f"{path} is missing; rebuild it with: {rebuild}")
    with open(path, encoding="utf-8") as f:
        return json.load(f)


# Data date per refreshed source ("Stand" in the app's source notes):
# "osm" = the Geofabrik extract's data timestamp, "trees"/"toilets" = fetch date.
STAND_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "stand.json")


def get_stand():
    try:
        with open(STAND_PATH, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def set_stand(key, value):
    stand = get_stand()
    stand[key] = value
    with open(STAND_PATH, "w", encoding="utf-8") as f:
        json.dump(stand, f, indent=1, sort_keys=True)
        f.write("\n")
