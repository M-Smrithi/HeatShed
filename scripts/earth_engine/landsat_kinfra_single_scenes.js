// HeatShed — export single clear Landsat 8/9 surface-temperature scenes for KINFRA Thumba
// Run at https://code.earthengine.google.com (non-commercial / academic registration).
//
// Why this script exists: the 2025-10-31 export had valid pixels ONLY over the sea; every land
// pixel (all 3,900 buildings, the whole campus) was masked. This version:
//   * masks ONLY fill, dilated cloud, cirrus, cloud and cloud shadow (QA_PIXEL bits 0-4).
//     It does NOT use bit 7, which is the WATER flag (keeping bit 7 keeps only sea pixels).
//   * reports, for every scene, how much of the CAMPUS (not the whole scene) is clear,
//   * exports only scenes whose campus is at least 90% clear.
// Output: one GeoTIFF per scene (EPSG:32643, 100 m, band LST_C in degrees C, -9999 = masked)
// plus a CSV listing every candidate scene. Upload both to HeatShed.

var centre = ee.Geometry.Point([76.8585355, 8.5538674]);
var region = centre.buffer(1500).bounds();
// Provisional campus outline is not needed here: a 600 m circle around the campus centre
// is used only to measure clear-sky coverage over the campus.
var campusProbe = ee.Geometry.Point([76.8592, 8.5537]).buffer(600);

function prep(img) {
  var qa = img.select('QA_PIXEL');
  var bad = qa.bitwiseAnd(0x1F).neq(0);          // bits 0-4: fill, dilated cloud, cirrus, cloud, shadow
  var lst = img.select('ST_B10').multiply(0.00341802).add(149.0).subtract(273.15).rename('LST_C');
  var clear = bad.not().reduceRegion({reducer: ee.Reducer.mean(), geometry: campusProbe, scale: 30}).get('QA_PIXEL');
  return lst.updateMask(bad.not())
    .set('campus_clear_fraction', clear)
    .copyProperties(img, ['system:time_start', 'SPACECRAFT_ID', 'CLOUD_COVER', 'LANDSAT_PRODUCT_ID']);
}

var scenes = ee.ImageCollection('LANDSAT/LC08/C02/T1_L2')
  .merge(ee.ImageCollection('LANDSAT/LC09/C02/T1_L2'))
  .filterBounds(region)
  .filterDate('2024-01-01', '2026-12-31')
  .map(prep);

var good = scenes.filter(ee.Filter.gte('campus_clear_fraction', 0.9)).sort('system:time_start', false);
print('Scenes over KINFRA:', scenes.size(), ' with campus >= 90% clear:', good.size());

var table = scenes.map(function (i) {
  return ee.Feature(null, {
    date: ee.Date(i.get('system:time_start')).format('YYYY-MM-dd'),
    satellite: i.get('SPACECRAFT_ID'), product_id: i.get('LANDSAT_PRODUCT_ID'),
    scene_cloud_cover: i.get('CLOUD_COVER'), campus_clear_fraction: i.get('campus_clear_fraction')
  });
});
Export.table.toDrive({collection: table, description: 'kinfra_landsat_scene_list', folder: 'HeatShed', fileFormat: 'CSV'});

// Export the 5 most recent good scenes (edit the number if you want more).
var list = good.toList(5);
var n = list.size().getInfo();
for (var k = 0; k < n; k++) {
  var img = ee.Image(list.get(k));
  var date = ee.Date(img.get('system:time_start')).format('YYYYMMdd').getInfo();
  var sat = ee.String(img.get('SPACECRAFT_ID')).getInfo().replace('LANDSAT_', 'L');
  Export.image.toDrive({
    image: img.toFloat(),
    description: 'KINFRA_' + sat + '_LST_' + date, folder: 'HeatShed',
    region: region, scale: 100, crs: 'EPSG:32643', maxPixels: 1e8,
    fileFormat: 'GeoTIFF', formatOptions: {noData: -9999}   // masked pixels = -9999 (HeatShed treats as no data)
  });
}
Map.centerObject(region, 14);
Map.addLayer(ee.Image(good.first()), {min: 26, max: 45, palette: ['313695', '74add1', 'fee090', 'f46d43', 'a50026']}, 'Latest good scene');
Map.addLayer(campusProbe, {color: 'red'}, 'Campus probe', false);
