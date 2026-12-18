"""Build the PROVISIONAL KINFRA Thumba campus layer from the OpenStreetMap export.

Run from the project root (with the backend venv active):
    python scripts/build_kinfra_provisional.py data/geo/kinfra_thumba_osm.geojson

Writes data/geo/kinfra_thumba_campus_provisional.geojson. Decisions (agreed 14 Dec 2026):
  * Campus boundary = OSM way/315265626 (tagged "Kinfra International Apparel Parks").
    It is treated as the KINFRA Thumba campus that contains BOTH the International Apparel
    Park and the Small Industries Park. The internal boundary between them is UNKNOWN.
  * OSM way/315265625 (unnamed industrial area to the east) is EXCLUDED.
  * Buildings whose centre lies inside the campus are "candidate campus buildings".
    None is labelled as a Small Industries Park building.
  * Softland India Ltd (Plot 14A, KINFRA Small Industries Park) is a probable anchor,
    from 4 user-collected Google Maps clicks; its building identity is unconfirmed.
"""
import json
import sys
from pathlib import Path

from pyproj import Geod, Transformer
from shapely.geometry import Point, mapping, shape
import warnings

from shapely.ops import transform

warnings.filterwarnings("ignore", category=DeprecationWarning)

CAMPUS = "way/315265626"
EXCLUDED = "way/315265625"
SOFTLAND_CLICKS = [(76.86003384018616, 8.552043872889481), (76.8600123825138, 8.552075701520202),
                   (76.85998064326175, 8.551855365187036), (76.85998064326175, 8.551842766347077)]
RETRIEVED = "2026-12-14"
ATTRIBUTION = "© OpenStreetMap contributors (ODbL 1.0). Most footprints: Microsoft Building Footprints via OSM."


def main(src, dst):
    geod = Geod(ellps="WGS84")
    utm = Transformer.from_crs(4326, 32643, always_xy=True).transform
    data = json.load(open(src))
    feats = {f["properties"].get("@id"): f for f in data["features"]}
    campus = shape(feats[CAMPUS]["geometry"])
    campus_m = transform(utm, campus)
    soft = Point(sum(x for x, _ in SOFTLAND_CLICKS) / 4, sum(y for _, y in SOFTLAND_CLICKS) / 4)
    soft_m = transform(utm, soft)

    out = [{"type": "Feature", "geometry": mapping(campus), "properties": {
        "heatshed_id": "KT-CAMPUS", "layer": "campus_boundary", "status": "provisional",
        "osm_id": CAMPUS, "osm_name": feats[CAMPUS]["properties"].get("name"),
        "area_acres": round(abs(geod.geometry_area_perimeter(campus)[0]) / 4046.86, 2),
        "note": "Treated as the KINFRA Thumba campus containing both the International Apparel Park and the "
                "Small Industries Park. Internal boundary between the two parks is UNKNOWN.",
        "source": ATTRIBUTION, "retrieved": RETRIEVED}}]
    cands = []
    for fid, f in feats.items():
        p = f["properties"]
        if "building" not in p or fid in (CAMPUS, EXCLUDED):
            continue
        g = shape(f["geometry"])
        if campus.contains(g.centroid):
            gm = transform(utm, g)
            cands.append((fid, p, g, gm))
    cands.sort(key=lambda c: (-c[2].centroid.y, c[2].centroid.x))
    clicks_m = [transform(utm, Point(x, y)) for x, y in SOFTLAND_CLICKS]

    def click_dist(c):
        return min(c[3].distance(q) for q in clicks_m)
    nearest = min(cands, key=click_dist)
    near_set = {c[0] for c in cands if click_dist(c) <= 10}
    for i, (fid, p, g, gm) in enumerate(cands, 1):
        is_anchor = fid == nearest[0]
        out.append({"type": "Feature", "geometry": mapping(g), "properties": {
            "heatshed_id": f"KT-C{i:03d}", "layer": "candidate_building",
            "status": "candidate_campus_building", "park_assignment": "unknown",
            "osm_id": fid, "osm_name": p.get("name"), "osm_building": p.get("building"),
            "footprint_area_m2": round(gm.area, 1), "distance_to_campus_edge_m": round(campus_m.boundary.distance(gm.centroid), 1),
            "probable_softland_building": is_anchor,
            "possible_softland_building": fid in near_set,
            "note": ("Nearest footprint to the Softland India pins (Plot 14A, KINFRA Small Industries Park); "
                     "identity unconfirmed." if is_anchor else "Inside KINFRA campus outline; park not confirmed."),
            "source": ATTRIBUTION if p.get("source") else "© OpenStreetMap contributors (ODbL 1.0)", "retrieved": RETRIEVED}})
    out.append({"type": "Feature", "geometry": mapping(soft), "properties": {
        "heatshed_id": "KT-ANCHOR-SOFTLAND", "layer": "anchor_point", "status": "probable_anchor_unconfirmed",
        "name": "Softland India Ltd (Plot 14A, KINFRA Small Industries Park)",
        "method": "Mean of 4 user-collected Google Maps clicks (spread 26 m); used only to verify location.",
        "address_source": "https://gtechindia.org/member/softland-india-limited",
        "nearest_footprint": nearest[0], "distance_to_nearest_footprint_m": round(click_dist(nearest), 1),
        "footprints_within_10m_of_a_click": sorted(near_set)}})
    Path(dst).parent.mkdir(parents=True, exist_ok=True)
    json.dump({"type": "FeatureCollection", "name": "kinfra_thumba_campus_provisional",
               "metadata": {"status": "PROVISIONAL", "retrieved": RETRIEVED, "attribution": ATTRIBUTION,
                            "excluded": {EXCLUDED: "unnamed industrial area east of campus; no evidence it is KINFRA"},
                            "candidate_buildings": len(cands)},
               "features": out}, open(dst, "w"))
    print(f"campus {out[0]['properties']['area_acres']} acres, {len(cands)} candidate buildings, "
          f"Softland anchor -> {nearest[0]} ({click_dist(nearest):.1f} m from nearest click; "
          f"{len(near_set)} footprints within 10 m). Wrote {dst}")


if __name__ == "__main__":
    src = sys.argv[1] if len(sys.argv) > 1 else "data/geo/kinfra_thumba_osm.geojson"
    main(src, "data/geo/kinfra_thumba_campus_provisional.geojson")
