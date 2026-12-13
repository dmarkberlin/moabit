"""Refresh the OpenStreetMap layers from Geofabrik's Brandenburg (mit Berlin) extract.

Replaces the Overpass API, which refuses this machine. Downloads
brandenburg-latest.osm.pbf (Berlin and Brandenburg in one file, ~300 MB) into
osm/ (gitignored) when Geofabrik has a newer one, checks its MD5, then rebuilds
the committed caches:

    data/amenities.json     layers.amenities
    data/cycle_lanes.json   layers.cycling
    data/greenspaces.json   layers.greenspace
    data/routes.json        layers.routes (clipped to Moabit)
    data/routes_full.json   layers.routes ("Vollständige Linien")
    data/osm_meta.json      the extract's data timestamp, shown as "Stand" in the legends

The Brandenburg file rather than Berlin's: the full S5 and S7 run out to
Strausberg and Potsdam, which a Berlin-only extract would cut off.

For each layer this reproduces the elements its Overpass QUERY returned
(same filters, same bbox semantics, same JSON shape, same order), then runs
them through that layer's own from_elements(), so the processing is shared.

    python -m layers.osm_extract            # download if newer, rebuild if downloaded
    python -m layers.osm_extract --force    # rebuild from the local file regardless

Needs the `osmium` package (pyosmium), which only this refresh uses; the app
itself never imports it (see requirements-refresh.txt).
"""
import email.utils
import hashlib
import json
import os
import re
import sys
import time

import osmium
import requests
from shapely.geometry import LineString, Point, box

from layers import amenities, cycling, greenspace, routes

ROOT = os.path.join(os.path.dirname(__file__), "..")
META_PATH = "data/osm_meta.json"
URL = "https://download.geofabrik.de/europe/germany/brandenburg-latest.osm.pbf"
PBF = os.path.join(ROOT, "osm", "brandenburg-latest.osm.pbf")
# A plain client name rather than the requests default; nothing identifying.
_HEADERS = {"User-Agent": "osm-extract-refresh/1.0"}

# The layers' shared Overpass bbox "(south,west,north,east)".
assert amenities.BBOX == cycling.BBOX == greenspace.BBOX == routes.BBOX
S, W, N, E = (float(v) for v in amenities.BBOX.strip("()").split(","))
_BBOX = box(W, S, E, N)

ROUTE_TYPES = {"bus", "tram", "subway", "light_rail"}
AREA_AMENITIES = {"school", "kindergarten"}             # nodes, ways and relations
NODE_AMENITIES = AREA_AMENITIES | {"pharmacy", "doctors", "clinic"}
NODE_SHOPS = {"supermarket", "convenience"}
GREEN_LEISURE = {"park", "garden", "playground", "sports_centre"}
GREEN_LANDUSE = {"grass", "recreation_ground"}
_CYCLEWAY_RE = re.compile("lane|track|opposite_lane")   # Overpass ~ is an unanchored search


# --- download ------------------------------------------------------------------------------

def download():
    """Fetch the extract if Geofabrik's is newer than ours. Returns True if downloaded."""
    os.makedirs(os.path.dirname(PBF), exist_ok=True)
    headers = dict(_HEADERS)
    if os.path.exists(PBF):
        headers["If-Modified-Since"] = email.utils.formatdate(os.path.getmtime(PBF), usegmt=True)
    with requests.get(URL, headers=headers, stream=True, timeout=60) as r:
        if r.status_code == 304:
            print("Extract is up to date:", _stamp(PBF))
            return False
        r.raise_for_status()
        expected = int(r.headers.get("Content-Length", 0))
        md5 = hashlib.md5()
        tmp = PBF + ".part"
        with open(tmp, "wb") as f:
            for chunk in r.iter_content(chunk_size=1 << 20):
                f.write(chunk)
                md5.update(chunk)
        modified = r.headers.get("Last-Modified")
    if expected and os.path.getsize(tmp) != expected:
        os.remove(tmp)
        raise RuntimeError(f"Incomplete download: {os.path.getsize(tmp)} of {expected} bytes")
    published = requests.get(URL + ".md5", headers=_HEADERS, timeout=30)
    published.raise_for_status()
    if published.text.split()[0] != md5.hexdigest():
        os.remove(tmp)
        raise RuntimeError("MD5 mismatch: download corrupted")
    os.replace(tmp, PBF)
    if modified:
        t = email.utils.parsedate_to_datetime(modified).timestamp()
        os.utime(PBF, (t, t))
    print(f"Downloaded {os.path.getsize(PBF) / 1e6:.0f} MB, extract of {_stamp(PBF)}")
    return True


def _stamp(path):
    return time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(os.path.getmtime(path)))


# --- extraction ----------------------------------------------------------------------------

def _pt(lon, lat):
    # Overpass prints coordinates with 7 decimals.
    return {"lat": round(lat, 7), "lon": round(lon, 7)}


def _bounds(coords):
    lons = [c[0] for c in coords]
    lats = [c[1] for c in coords]
    return {"minlat": round(min(lats), 7), "minlon": round(min(lons), 7),
            "maxlat": round(max(lats), 7), "maxlon": round(max(lons), 7)}


def _centre(coords):
    # Overpass "out center" is the centre of the bounding box.
    b = _bounds(coords)
    return {"lat": round((b["minlat"] + b["maxlat"]) / 2, 7),
            "lon": round((b["minlon"] + b["maxlon"]) / 2, 7)}


def _in_bbox(lon, lat):
    return W <= lon <= E and S <= lat <= N


def _touches_bbox(coords):
    """Overpass way(bbox): a node inside, or a segment crossing the box."""
    if any(_in_bbox(*c) for c in coords):
        return True
    b = _bounds(coords)
    if b["maxlon"] < W or b["minlon"] > E or b["maxlat"] < S or b["minlat"] > N:
        return False
    return len(coords) > 1 and LineString(coords).intersects(_BBOX)


def _is_cycle(tags):
    return (tags.get("highway") == "cycleway"
            or ("cycleway" in tags and _CYCLEWAY_RE.search(tags["cycleway"]))
            or tags.get("bicycle") == "designated")


def _is_green(tags):
    return tags.get("leisure") in GREEN_LEISURE or tags.get("landuse") in GREEN_LANDUSE


def extract(pbf=PBF):
    t0 = time.time()

    # Pass 1: the relations, and which ways and nodes they need.
    rels = {}
    for r in osmium.FileProcessor(pbf, osmium.osm.RELATION):
        t = r.tags
        if t.get("route") in ROUTE_TYPES or t.get("amenity") in AREA_AMENITIES:
            rels[r.id] = {"tags": dict(t),
                          "members": [(m.type, m.ref, m.role) for m in r.members]}
    member_ways = {ref for rel in rels.values() for typ, ref, _ in rel["members"] if typ == "w"}
    member_nodes = {ref for rel in rels.values() for typ, ref, _ in rel["members"] if typ == "n"}
    print(f"  pass 1: {len(rels)} route/school relations ({time.time() - t0:.0f} s)")

    # Pass 2: nodes and ways with locations. Only amenity/shop nodes reach Python;
    # every node still goes into the location cache that builds way geometry.
    fp = (osmium.FileProcessor(pbf, osmium.osm.NODE | osmium.osm.WAY)
          .with_locations()
          .with_filter(osmium.filter.KeyFilter("amenity", "shop").enable_for(osmium.osm.NODE)))
    amenity_nodes, amenity_ways, cycle_ways, green_ways = [], [], [], []
    way_geom = {}  # relation member ways: id -> coords
    for o in fp:
        if o.is_node():
            t = o.tags
            if (t.get("amenity") in NODE_AMENITIES or t.get("shop") in NODE_SHOPS) \
                    and _in_bbox(o.location.lon, o.location.lat):
                amenity_nodes.append({"type": "node", "id": o.id,
                                      **_pt(o.location.lon, o.location.lat), "tags": dict(t)})
            continue
        t = o.tags
        wanted = o.id in member_ways
        amen = t.get("amenity") in AREA_AMENITIES
        cyc = _is_cycle(t)
        grn = _is_green(t)
        if not (wanted or amen or cyc or grn):
            continue
        coords = [(n.lon, n.lat) for n in o.nodes if n.location.valid()]
        if not coords:
            continue
        if wanted:
            way_geom[o.id] = coords
        if not (amen or cyc or grn) or not _touches_bbox(coords):
            continue
        node_ids = [n.ref for n in o.nodes]
        tags = dict(t)
        if amen:
            amenity_ways.append({"type": "way", "id": o.id, "center": _centre(coords),
                                 "nodes": node_ids, "tags": tags})
        if cyc or grn:
            el = {"type": "way", "id": o.id, "bounds": _bounds(coords), "nodes": node_ids,
                  "geometry": [_pt(*c) for c in coords], "tags": tags}
            if cyc:
                cycle_ways.append(el)
            if grn:
                green_ways.append(el)
    locations = fp.node_location_storage
    print(f"  pass 2: ways and nodes ({time.time() - t0:.0f} s)")

    def node_loc(ref):
        try:
            loc = locations.get(ref)
        except KeyError:
            return None
        return (loc.lon, loc.lat) if loc.valid() else None

    # Relations: keep those with a member inside the bbox (Overpass relation(bbox)).
    route_rels, amenity_rels = [], []
    for rid in sorted(rels):
        rel = rels[rid]
        members, all_coords, touches = [], [], False
        for typ, ref, role in rel["members"]:
            if typ == "w":
                coords = way_geom.get(ref, [])
                members.append({"type": "way", "ref": ref, "role": role,
                                "geometry": [_pt(*c) for c in coords]})
                if coords:
                    all_coords.extend(coords)
                    touches = touches or _touches_bbox(coords)
            elif typ == "n":
                loc = node_loc(ref)
                m = {"type": "node", "ref": ref, "role": role}
                if loc:
                    m.update(_pt(*loc))
                    all_coords.append(loc)
                    touches = touches or _in_bbox(*loc)
                members.append(m)
            else:
                members.append({"type": "relation", "ref": ref, "role": role})
        if not touches:
            continue
        if rel["tags"].get("route") in ROUTE_TYPES:
            route_rels.append({"type": "relation", "id": rid, "bounds": _bounds(all_coords),
                               "members": members, "tags": rel["tags"]})
        if rel["tags"].get("amenity") in AREA_AMENITIES:
            amenity_rels.append({"type": "relation", "id": rid, "center": _centre(all_coords),
                                 "members": [{k: m[k] for k in ("type", "ref", "role")} for m in members],
                                 "tags": rel["tags"]})

    def by_id(els):
        return sorted(els, key=lambda e: e["id"])

    print(f"  done ({time.time() - t0:.0f} s)")
    return {
        "amenities": by_id(amenity_nodes) + by_id(amenity_ways) + amenity_rels,
        "cycle_lanes": by_id(cycle_ways),
        "greenspaces": by_id(green_ways),
        "routes": route_rels,
    }


# --- caches --------------------------------------------------------------------------------

def data_timestamp(pbf=PBF):
    """The OSM data state of the extract (its replication timestamp, UTC)."""
    return osmium.io.Reader(pbf, osmium.osm.NOTHING).header().get("osmosis_replication_timestamp")


def build(pbf=PBF):
    stamp = data_timestamp(pbf)
    els = extract(pbf)
    outputs = {
        amenities.CACHE_PATH: amenities.from_elements(els["amenities"]),
        cycling.CACHE_PATH: els["cycle_lanes"],
        greenspace.CACHE_PATH: greenspace.from_elements(els["greenspaces"]),
        routes.CACHE_PATH: routes.from_elements(els["routes"]),
        routes.FULL_CACHE_PATH: routes.full_from_elements(els["routes"]),
    }
    for rel_path, rows in outputs.items():
        if not rows:
            raise RuntimeError(f"Nothing extracted for {rel_path}; caches left unchanged")
    for rel_path, rows in outputs.items():
        path = os.path.join(ROOT, rel_path)
        before = _count(path)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(rows, f)
        print(f"  {rel_path}: {before} -> {len(rows)}")
    with open(os.path.join(ROOT, META_PATH), "w", encoding="utf-8") as f:
        json.dump({"source": "Geofabrik brandenburg-latest.osm.pbf", "timestamp": stamp}, f)
    print(f"  OSM data as of {stamp}")


def _count(path):
    try:
        with open(path, encoding="utf-8") as f:
            return len(json.load(f))
    except (OSError, ValueError):
        return "none"


def main(argv):
    print(time.strftime("%Y-%m-%d %H:%M"), "OSM refresh")
    downloaded = download()
    if downloaded or "--force" in argv:
        build()
    else:
        print("No new extract; caches unchanged (use --force to rebuild).")


if __name__ == "__main__":
    os.chdir(ROOT)  # the layers' CACHE_PATHs are relative to the project root
    main(sys.argv[1:])
