"""Scheduled refresh of the dashboard's regularly updated caches.

Run every four weeks by the Windows task "Moabit data refresh" (log:
osm/refresh.log). Never commits: changed files in data/ are left for review.

    python -m layers.refresh            # OSM only if Geofabrik has a newer extract
    python -m layers.refresh --force    # rebuild the OSM layers regardless

Steps (each runs even if an earlier one fails; exit code 1 if any failed):
  - OSM layers from the Geofabrik extract   layers.osm_extract
  - Trees (Baumbestand WFS)                 layers.trees
  - Public toilets (toiletten WFS)          layers.toilets
The WFS caches are rewritten each time, but come out byte-identical when the
source has not changed, so they only show up in git when something did.
"""
import os
import sys
import time
import traceback

from layers import osm_extract, toilets, trees


def main(argv):
    print(time.strftime("%Y-%m-%d %H:%M"), "data refresh")
    failed = []
    for name, step in [
        ("OSM", lambda: osm_extract.main(argv)),
        ("Bäume", trees.precompute),
        ("Toiletten", toilets.precompute),
    ]:
        try:
            step()
        except Exception:
            failed.append(name)
            traceback.print_exc()
    print("Failed: " + ", ".join(failed) if failed else "All steps done.")
    print()
    return 1 if failed else 0


if __name__ == "__main__":
    os.chdir(os.path.join(os.path.dirname(__file__), ".."))  # cache paths are project-relative
    sys.exit(main(sys.argv[1:]))
