"""Landsat surface-temperature ingestion, validation and serving.

* Raw GeoTIFFs in data/raw/landsat/ are NEVER modified. Each file is identified by its SHA-256,
  so the same file is never ingested twice.
* Optional sidecar <name>.json holds metadata the GeoTIFF lacks (satellite, date, cloud cover).
* Validation: one band, projected CRS, values in a plausible land-surface range, no-data handled
  (NaN, the file's nodata tag, or -9999), and how many VALID pixels overlap the provisional campus.
* Display image: reprojected to Web Mercator with NEAREST resampling (no smoothing, so no
  invented detail), coloured, invalid pixels fully transparent.
* Satellite data is historical surface-temperature context. It never creates alerts.
"""
import hashlib
import json
import re
from pathlib import Path

import numpy as np
import rasterio
from pyproj import Transformer
from rasterio.warp import Resampling, calculate_default_transform, reproject

from app.config import BACKEND_DIR
from app.db import connect

ROOT = BACKEND_DIR.parent
RAW_DIR = ROOT / "data" / "raw" / "landsat"
OUT_DIR = ROOT / "data" / "processed" / "landsat"
CAMPUS_FILE = ROOT / "data" / "geo" / "kinfra_thumba_campus_provisional.geojson"
PLAUSIBLE = (-20.0, 80.0)          # °C land-surface temperature sanity range
LEGEND = (24.0, 48.0)              # fixed colour scale so scenes are comparable
STOPS = ["#313695", "#4575b4", "#74add1", "#fee090", "#fdae61", "#f46d43", "#d73027", "#a50026"]


def _corner(t, col, row):
    """Map pixel-corner (col, row) to CRS x, y (works with every affine version)."""
    return t.c + t.a * col + t.b * row, t.f + t.d * col + t.e * row


def _rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def colorize(values):
    """Map °C to RGBA (uint8). NaN -> transparent."""
    t = np.clip((values - LEGEND[0]) / (LEGEND[1] - LEGEND[0]), 0, 1) * (len(STOPS) - 1)
    i = np.minimum(np.floor(np.nan_to_num(t)).astype(int), len(STOPS) - 2)
    f = np.nan_to_num(t) - i
    a = np.array([_rgb(c) for c in STOPS], dtype=float)
    rgb = a[i] * (1 - f[..., None]) + a[i + 1] * f[..., None]
    alpha = np.where(np.isfinite(values), 215, 0)
    return np.dstack([rgb, alpha]).astype(np.uint8)


def _write_png(path: Path, rgba):
    """Write an RGBA PNG with GDAL (already installed with rasterio; no extra image library)."""
    import warnings
    from rasterio.errors import NotGeoreferencedWarning
    warnings.simplefilter("ignore", NotGeoreferencedWarning)   # a display PNG has no georeference by design
    with rasterio.Env(GDAL_PAM_ENABLED="NO"):
        with rasterio.open(path, "w", driver="PNG", width=rgba.shape[1], height=rgba.shape[0], count=4, dtype="uint8") as dst:
            for i in range(4):
                dst.write(rgba[..., i], i + 1)


def _sidecar(path: Path) -> dict:
    side = path.with_suffix(".json")
    meta = json.loads(side.read_text()) if side.exists() else {}
    m = re.search(r"_(L[89]|Landsat)_LST_(\d{8})", path.name)
    if m:
        meta.setdefault("acquisition_date", f"{m.group(2)[:4]}-{m.group(2)[4:6]}-{m.group(2)[6:]}")
        if m.group(1) in ("L8", "L9"):
            meta.setdefault("satellite", f"Landsat {m.group(1)[1]}")
    return meta


def _campus_overlap(arr, transform, crs):
    """Count pixels touching the provisional campus and how many of them are valid."""
    if not CAMPUS_FILE.exists():
        return {"available": False}
    from shapely.geometry import box, shape
    import shapely
    g = json.loads(CAMPUS_FILE.read_text())
    campus = shape(next(f for f in g["features"] if f["properties"].get("layer") == "campus_boundary")["geometry"])
    tr = Transformer.from_crs(4326, crs, always_xy=True)
    cm = shapely.transform(campus, lambda xy: np.column_stack(tr.transform(xy[:, 0], xy[:, 1])))
    touching, valid, vals, weights = 0, 0, [], []
    h, w = arr.shape
    for r in range(h):
        for c in range(w):
            x0, y0 = _corner(transform, c, r)
            x1, y1 = _corner(transform, c + 1, r + 1)
            px = box(min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
            share = px.intersection(cm).area / px.area if px.intersects(cm) else 0
            if share > 0:
                touching += 1
                if np.isfinite(arr[r, c]):
                    valid += 1
                    vals.append(float(arr[r, c]))
                    weights.append(share)
    out = {"available": True, "pixels_touching": touching, "valid_pixels_touching": valid,
           "boundary": "provisional (OpenStreetMap way/315265626), not an official KINFRA boundary"}
    if vals:
        v, wt = np.array(vals), np.array(weights)
        out.update({"area_weighted_mean_c": round(float((v * wt).sum() / wt.sum()), 2),
                    "min_c": round(float(v.min()), 2), "max_c": round(float(v.max()), 2)})
    return out


def ingest(path: Path, meta: dict | None = None) -> dict:
    """Validate a GeoTIFF and register it. Returns the observation record (existing one if duplicate)."""
    path = Path(path)
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    with connect() as con:
        old = con.execute("SELECT * FROM satellite_observations WHERE sha256=?", (sha,)).fetchone()
        if old:
            return _row(old)
    meta = {**_sidecar(path), **(meta or {})}
    issues = []
    with rasterio.open(path) as src:
        if src.count != 1:
            raise ValueError(f"Expected 1 band, found {src.count}")
        if src.crs is None or not src.crs.is_projected:
            raise ValueError("Raster has no projected CRS; cannot place it on the map reliably")
        arr = src.read(1).astype("float64")
        nodata_rule = "NaN"
        if src.nodata is not None and not np.isnan(src.nodata):
            arr[arr == src.nodata] = np.nan
            nodata_rule = f"NaN or nodata tag {src.nodata}"
        arr[arr <= -9990] = np.nan
        finite = arr[np.isfinite(arr)]
        out_of_range = int(((finite < PLAUSIBLE[0]) | (finite > PLAUSIBLE[1])).sum())
        if out_of_range:
            issues.append(f"{out_of_range} pixels outside the plausible {PLAUSIBLE[0]}–{PLAUSIBLE[1]} °C range were treated as invalid "
                          "(check the file is in °C, not Kelvin or raw digital numbers)")
            arr[(arr < PLAUSIBLE[0]) | (arr > PLAUSIBLE[1])] = np.nan
            finite = arr[np.isfinite(arr)]
        crs, transform, (h, w) = src.crs, src.transform, arr.shape
        res = abs(transform.a)
        b = src.bounds
        to_ll = Transformer.from_crs(crs, 4326, always_xy=True)
        corners = [to_ll.transform(x, y) for x, y in ((b.left, b.bottom), (b.left, b.top), (b.right, b.bottom), (b.right, b.top))]
        bounds_ll = [[min(c[1] for c in corners), min(c[0] for c in corners)], [max(c[1] for c in corners), max(c[0] for c in corners)]]
        # Web Mercator image for Leaflet, nearest-neighbour so each 100 m pixel stays a block
        dst_crs = "EPSG:3857"
        dt, dw, dh = calculate_default_transform(crs, dst_crs, w, h, *b)
        dst = np.full((dh, dw), np.nan)
        reproject(arr, dst, src_transform=transform, src_crs=crs, dst_transform=dt, dst_crs=dst_crs,
                  resampling=Resampling.nearest, src_nodata=np.nan, dst_nodata=np.nan)
        from_merc = Transformer.from_crs(3857, 4326, always_xy=True)
        x0, y1 = _corner(dt, 0, 0)
        x1, y0 = _corner(dt, dw, dh)
        sw = from_merc.transform(x0, y0)
        ne = from_merc.transform(x1, y1)
    if res > 60:
        issues.append(f"Resolution {res:.0f} m: Landsat thermal data is about 100 m; values describe blocks, not individual roofs")
    campus = _campus_overlap(arr, transform, crs)
    if campus.get("available") and campus["valid_pixels_touching"] == 0:
        issues.append("No valid pixels over the provisional campus: every campus pixel is masked (cloud/QA). "
                      "This observation cannot describe the campus.")
    if finite.size == 0:
        issues.append("The raster has no valid pixels at all.")
    usable = bool(campus.get("valid_pixels_touching", 0) >= max(3, 0.5 * campus.get("pixels_touching", 0)))
    stats = ({"min_c": round(float(finite.min()), 4), "max_c": round(float(finite.max()), 4), "mean_c": round(float(finite.mean()), 4),
              "median_c": round(float(np.median(finite)), 4), "std_c": round(float(finite.std()), 4)} if finite.size else {})
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    img_name = f"{sha[:16]}.png"
    _write_png(OUT_DIR / img_name, colorize(dst))
    from app.services.auth import iso, now_utc
    rec = {
        "file_name": path.name, "sha256": sha, "satellite": meta.get("satellite"), "acquisition_date": meta.get("acquisition_date"),
        "product_id": meta.get("product_id") or meta.get("product"), "scene_cloud_cover": meta.get("scene_cloud_cover"),
        "processing_note": meta.get("processing_note"), "crs": str(crs), "width": w, "height": h, "res_m": res,
        "bounds_native": json.dumps([b.left, b.bottom, b.right, b.top]), "bounds_latlon": json.dumps(bounds_ll),
        "nodata_rule": nodata_rule, "valid_pixels": int(finite.size), "total_pixels": int(w * h), "stats": json.dumps(stats),
        "campus": json.dumps(campus), "usable_for_campus": int(usable),
        "status": "usable" if usable else "not usable for campus", "issues": json.dumps(issues),
        "source": meta.get("source", "Landsat Collection 2 Level-2 (USGS)"), "image_file": img_name,
        "image_bounds_latlon": json.dumps([[sw[1], sw[0]], [ne[1], ne[0]]]), "ingested_at": iso(now_utc()),
    }
    with connect() as con:
        cols = ",".join(rec)
        cur = con.execute(f"INSERT INTO satellite_observations ({cols}) VALUES ({','.join('?' * len(rec))})", list(rec.values()))
        return _row(con.execute("SELECT * FROM satellite_observations WHERE id=?", (cur.lastrowid,)).fetchone())


def ingest_folder() -> list[dict]:
    """Register any new GeoTIFFs found in data/raw/landsat (safe to call repeatedly)."""
    out = []
    if RAW_DIR.exists():
        for p in sorted(RAW_DIR.glob("*.tif")):
            try:
                out.append(ingest(p))
            except Exception as e:  # keep startup working; report the problem
                out.append({"file_name": p.name, "status": "failed", "issues": [str(e)]})
    return out


def _row(r) -> dict:
    d = dict(r)
    for k in ("bounds_native", "bounds_latlon", "stats", "campus", "issues", "image_bounds_latlon"):
        d[k] = json.loads(d[k])
    d["usable_for_campus"] = bool(d["usable_for_campus"])
    d["data_class"] = "REAL SATELLITE OBSERVATION"
    d["legend"] = {"min_c": LEGEND[0], "max_c": LEGEND[1], "stops": STOPS}
    d["caveats"] = ["Land-surface temperature (skin temperature of the ground and roofs), not air or indoor temperature",
                    "About 100 m resolution: one value covers many buildings",
                    "A single past overpass, not real-time monitoring"]
    return d


def list_observations():
    with connect() as con:
        return [_row(r) for r in con.execute("SELECT * FROM satellite_observations ORDER BY acquisition_date DESC, id DESC")]


def get(obs_id):
    with connect() as con:
        r = con.execute("SELECT * FROM satellite_observations WHERE id=?", (obs_id,)).fetchone()
        return _row(r) if r else None


def pixel(obs_id, lat, lon):
    o = get(obs_id)
    if o is None:
        return None
    with rasterio.open(RAW_DIR / o["file_name"]) as src:
        x, y = Transformer.from_crs(4326, src.crs, always_xy=True).transform(lon, lat)
        row, col = src.index(x, y)
        if not (0 <= row < src.height and 0 <= col < src.width):
            return {"inside": False, "value_c": None, "reason": "Outside the satellite image"}
        v = float(src.read(1)[row, col])
        if src.nodata is not None and v == src.nodata:
            v = float("nan")
        cx, cy = src.xy(row, col)
    ok = np.isfinite(v) and PLAUSIBLE[0] <= v <= PLAUSIBLE[1]
    clon, clat = Transformer.from_crs(src.crs, 4326, always_xy=True).transform(cx, cy)
    return {"inside": True, "row": int(row), "col": int(col), "value_c": round(v, 2) if ok else None,
            "reason": None if ok else "Masked pixel (cloud, shadow or quality flag) — no valid measurement",
            "pixel_centre": [clat, clon], "pixel_size_m": o["res_m"], "acquisition_date": o["acquisition_date"],
            "data_class": "REAL SATELLITE OBSERVATION"}


def image_path(obs_id):
    o = get(obs_id)
    return OUT_DIR / o["image_file"] if o else None
