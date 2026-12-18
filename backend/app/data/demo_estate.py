"""Fictional demo estate used by the working application.

EVERYTHING in this file is synthetic. The estate, building names and properties are
invented for demonstration. They do not describe KINFRA or any real site.
Coordinates are local metres (x east, y north) on a made-up plan, not latitude/longitude,
so the demo can never be mistaken for a real place on a map.
"""

ESTATE = {
    "id": "demo",
    "name": "HeatShed Demo Estate (fictional)",
    "kind": "fictional_demo",
    "crs": "local-metres",
    "description": "Invented 16-building industrial estate used to demonstrate HeatShed. "
    "All building properties, weather and indoor readings are synthetic.",
    "provenance": "synthetic",
}

# Roof constructions. Values are typical textbook magnitudes chosen for a simplified model,
# documented in docs/assumptions/thermal_model.md. They are not measurements.
#   absorptance: share of sunlight the outer roof surface absorbs (0-1)
#   emissivity:  how well the outer surface radiates heat to the sky (0-1)
#   u_in:        W/m2K, heat transfer from roof node to indoor air
#   c_roof:      J/m2K, heat capacity of the roof per m2
#   rad_share:   how strongly occupants feel the roof's heat as radiation (inner-surface
#                temperature share x underside emissivity; low for insulated or bare shiny sheet)
ROOF_TYPES = {
    "metal_bare": {"label": "Bare metal sheet (weathered)", "absorptance": 0.80, "emissivity": 0.30, "u_in": 2.5, "c_roof": 4000, "rad_share": 0.3},
    "metal_painted_dark": {"label": "Metal sheet, dark paint", "absorptance": 0.90, "emissivity": 0.90, "u_in": 3.5, "c_roof": 4000, "rad_share": 0.5},
    "metal_insulated": {"label": "Metal sheet with 50 mm insulation", "absorptance": 0.80, "emissivity": 0.30, "u_in": 0.7, "c_roof": 6000, "rad_share": 0.12},
    "asbestos_cement": {"label": "Fibre-cement sheet", "absorptance": 0.70, "emissivity": 0.90, "u_in": 3.0, "c_roof": 12000, "rad_share": 0.6},
    "rcc_slab": {"label": "Concrete (RCC) slab", "absorptance": 0.65, "emissivity": 0.90, "u_in": 2.5, "c_roof": 300000, "rad_share": 0.6},
    "metal_cool_coated": {"label": "Metal sheet, white reflective coating", "absorptance": 0.25, "emissivity": 0.85, "u_in": 3.5, "c_roof": 4000, "rad_share": 0.5},
}

# Building list. x, y = plan position of the south-west corner (m); w, d = width, depth (m).
# ach = air changes per hour (ventilation); machine_w_m2 = machine heat during shifts.
BUILDINGS = [
    # id,     name,                    x,   y,   w,  d,  h,  roof,                  ach, mach, workers, workload,   use
    ("B-01", "Shed B-01 Packaging",      0,   0,  40, 30,  7, "metal_bare",          10,   6,  25, "light",    "Packaging"),
    ("B-02", "Shed B-02 Fabrication",   55,   0,  50, 30,  8, "metal_bare",           8,  25,  30, "heavy",    "Metal fabrication"),
    ("B-03", "Shed B-03 Garments",     120,   0,  45, 35,  7, "asbestos_cement",      9,  10,  60, "light",    "Garment stitching"),
    ("B-04", "Shed B-04 Printing",     180,   0,  40, 30,  7, "rcc_slab",             6,  18,  20, "moderate", "Printing"),
    ("B-05", "Shed B-05 Food processing", 0,  45,  45, 35,  7, "metal_insulated",     10,  20,  35, "moderate", "Food processing"),
    ("B-06", "Shed B-06 Plastics",      60,  45,  45, 35,  8, "metal_painted_dark",   7,  30,  25, "moderate", "Plastic moulding"),
    ("B-07", "Shed B-07 Electronics",  120,  45,  40, 30,  6, "rcc_slab",             8,   8,  40, "light",    "Electronics assembly"),
    ("B-08", "Shed B-08 Warehouse",    175,  45,  60, 40,  9, "metal_bare",           4,   2,   8, "moderate", "Warehouse"),
    ("B-09", "Shed B-09 Woodwork",       0,  95,  40, 30,  7, "asbestos_cement",     12,  12,  18, "heavy",    "Woodwork"),
    ("B-10", "Shed B-10 Pharma packing", 55, 95,  40, 30,  6, "metal_insulated",      8,  10,  30, "light",    "Pharmaceutical packing"),
    ("B-11", "Shed B-11 Workshop",     110,  95,  35, 25,  7, "metal_cool_coated",    9,  15,  15, "moderate", "Maintenance workshop"),
    ("B-12", "Shed B-12 Assembly",     160,  95,  50, 30,  7, "metal_painted_dark",   4,  18,  45, "moderate", "Assembly line"),
    ("B-13", "Shed B-13 Textiles",       0, 140,  50, 35,  8, "metal_bare",           6,  15,  50, "moderate", "Textile finishing"),
    ("B-14", "Shed B-14 Ceramics",      65, 140,  40, 30,  8, "rcc_slab",            10,  40,  20, "heavy",    "Ceramics kiln hall"),
    ("B-15", "Shed B-15 Office block", 120, 140,  30, 20,  4, "rcc_slab",             6,   8,  30, "light",    "Offices"),
    ("B-16", "Shed B-16 Cold-chain dock", 165, 140, 45, 25,  7, "metal_insulated",    6,   5,  12, "moderate", "Loading dock"),
]

SHIFT = {"start_hour": 8, "end_hour": 17, "workdays": [0, 1, 2, 3, 4, 5]}  # Mon-Sat, 08:00-17:00


def building_records():
    out = []
    for (bid, name, x, y, w, d, h, roof, ach, mach, workers, workload, use) in BUILDINGS:
        rt = ROOF_TYPES[roof]
        footprint = {"type": "Polygon", "coordinates": [[[x, y], [x + w, y], [x + w, y + d], [x, y + d], [x, y]]]}
        out.append({
            "id": bid, "estate_id": ESTATE["id"], "name": name, "use_type": use,
            "footprint": footprint, "centroid_x": x + w / 2, "centroid_y": y + d / 2,
            "floor_area_m2": float(w * d), "width_m": float(w), "depth_m": float(d), "height_m": float(h),
            "roof_type": roof, "roof_label": rt["label"], "has_insulation": int(roof == "metal_insulated"),
            "ach": float(ach), "machine_w_m2": float(mach), "workers": workers, "workload_class": workload,
            "acclimatised": 1, "provenance": "synthetic (fictional demo estate)",
        })
    return out
