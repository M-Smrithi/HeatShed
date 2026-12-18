# KINFRA Small Industries Park, Thumba — provisional geography (14 Dec 2026)

**Target:** KINFRA Small Industries Park, Menamkulam, Thumba, Thiruvananthapuram, Kerala.

## Verified
- KINFRA's 2025 brochure lists a "KINFRA Small Industries Park" in Thiruvananthapuram, separate
  from the International Apparel Park, Film & Video Park and Mini Industrial Park. No locality,
  area or map is given.
- Softland India Ltd's published address: "Plot No. 14A, Kinfra Small Industries Park,
  Menamkulam, St. Xavier's College P.O., Thumba, Thiruvananthapuram 695586" (GTECH member page).

## Provisional interpretation (agreed with the team)
- OSM way/315265626 (tagged "Kinfra International Apparel Parks", 105.74 acres) is treated as
  the **KINFRA Thumba campus**, containing both the Apparel Park and the Small Industries Park.
- Evidence: all 4 Softland map clicks and the Google "Kinfra Industrial Park" pin fall inside it;
  the Google "Apparel Parks" pin sits 27 m outside its north-west tip.
- OSM way/315265625 (unnamed industrial area, 68.8 acres, ~300 m east of Softland) is **excluded**:
  no name, pin or company links it to KINFRA.
- 224 buildings inside the campus outline = **candidate campus buildings**, park unknown.
- Softland anchor: nearest footprint way/1202335858 (1.5 m from the nearest click); 4 footprints
  lie within 10 m of a click, so the building identity is unconfirmed.

## Unknown
- The internal boundary between the Apparel Park and the Small Industries Park.
- Whether the OSM campus outline matches KINFRA's legal boundary (official Apparel Park area
  is 95.83 acres; OSM outline is 105.74 acres).

## Needed to confirm
Official plot layout plan of the Small Industries Park (KINFRA, kinfra.org/contact), or a photo
of the site layout board.

## Data quality
- 10,670 of 12,396 features in the export are Microsoft ML-traced footprints (may merge or miss sheds).
- Landsat thermal pixels (~100 m native) are far larger than typical buildings here
  (median footprint 148 m²): satellite heat can compare zones, not individual buildings.

## Files
- `data/geo/kinfra_thumba_osm.geojson` — raw Overpass export (user, 14 Dec 2026). **Not published in the public repository** (it is 9.4 MB and carries OSM contact tags of local businesses). To rebuild the outline, export the area around KINFRA Small Industries Park, Menamkulam (about 8.55 N, 76.86 E) from https://overpass-turbo.eu as GeoJSON (buildings, landuse and amenities), save it at that path and run `python scripts/build_kinfra_provisional.py`.
- `data/geo/kinfra_thumba_campus_provisional.geojson` — built by `scripts/build_kinfra_provisional.py`

Attribution: © OpenStreetMap contributors, ODbL 1.0.
