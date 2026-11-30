---
name: geospatial-dataset-extraction
description: >-
  Discover, inspect, paginate, and extract public municipal, county, or regional
  geospatial datasets (addresses, parcels, building footprints, roads, zoning)
  from ArcGIS REST APIs, FeatureServers, MapServers, or Open Data portals. Converts
  and exports features into standard WGS84 GeoJSON and flat CSV formats, and generates
  interactive WebGL map viewers using enterprise-compliant non-OSM basemaps.
---

# Geospatial Dataset Discovery, Extraction & Mapping

This skill guides the discovery, query construction, automated batch extraction, coordinate reprojection, multi-format export, and interactive WebGL visualization of public municipal, county, or regional geospatial datasets.

---

## 1. Source Discovery & Endpoint Resolution

When locating an authoritative geospatial dataset for a geographic jurisdiction (city, county, or region):

1. **Prioritize Authoritative Portals**:
   - Check local municipal or county GIS open data hubs (typically powered by ArcGIS Hub, e.g., `<jurisdiction>gis.opendata.arcgis.com` or `data.<jurisdiction>.gov`).
   - Query global aggregators like [OpenAddresses](https://github.com/openaddresses/openaddresses/tree/master/sources) to find the verified upstream `data` URL for the region:
     ```text
     https://raw.githubusercontent.com/openaddresses/openaddresses/master/sources/us/<state>/<county_or_city>.json
     ```
2. **Resolve to the Underlying REST Endpoint**:
   - Web portals expose underlying ESRI REST endpoints ending in `/FeatureServer/<layerId>` or `/MapServer/<layerId>`.
   - The query interface is located at:
     ```text
     https://<server>/arcgis/rest/services/<Service>/FeatureServer/<layer_id>/query
     ```

---

## 2. Layer Inspection & Pre-Flight Analysis

Before downloading data, probe the service metadata by appending `?f=json`:

```bash
curl -s "https://<service-url>/FeatureServer/<layer_id>?f=json"
```

Inspect these critical properties:
- **`maxRecordCount`**: Maximum features returned per HTTP request (typically `1000` or `2000`). Requests exceeding this limit will truncate data unless paginated.
- **`supportsPagination`**: Must be `true` to use `resultOffset`.
- **`objectIdFieldName`**: The unique identifier column (e.g., `OBJECTID`, `FID`, `GLOBALID`) required for deterministic ordering.
- **`spatialReference`**: The native coordinate system (e.g., State Plane, UTM). Usually needs server-side reprojection to WGS84 (`outSR=4326`).
- **`fields`**: Identify boundary or status filters (e.g., `CITY`, `MUNICIPALITY`, `IN_CITY_LIMITS`, `STATUS = 'ACTIVE'`).

### Pre-Flight Count Check
Always verify the total number of matching records before fetching features:

```bash
curl -s "https://<service-url>/FeatureServer/<layer_id>/query?where=1%3D1&returnCountOnly=true&f=json"
```

---

## 3. Query Construction Rules

To ensure reliable, lossless extraction:

1. **Coordinate System Reprojection (`outSR=4326`)**:
   - Never rely on local State Plane or projected coordinates for web deliverables.
   - Pass `outSR=4326` to force the ArcGIS server to dynamically reproject geometry to WGS 84 (`[longitude, latitude]`).
2. **Deterministic Ordering (`orderByFields=<OID> ASC`)**:
   - When paginating with offsets, records must have a fixed sort order.
   - Always sort ascending by the layer's primary key (`orderByFields=OBJECTID+ASC`) to prevent duplicate or skipped records across batch boundaries.
3. **Format Selection (`f=geojson`)**:
   - Request GeoJSON directly (`f=geojson`) from the FeatureServer rather than proprietary ESRI JSON.

---

## 4. Automated Batch Extraction Pipeline

Because servers restrict responses to `maxRecordCount` features, loop across sequential batches using offsets:

```text
Offset = 0
While Offset < TotalRecords:
    Query:
        where = <FilterCondition>
        outFields = *
        outSR = 4326
        orderByFields = <OID> ASC
        resultOffset = Offset
        resultRecordCount = MaxRecordCount
        f = geojson
    Append batch features to collection
    Offset += length(batch.features)
```

### Ready-to-Use Helper Scripts

- **Python (Preferred)**: [extract_arcgis_dataset.py](./scripts/extract_arcgis_dataset.py) (uses standard library only: `urllib`, `json`, `csv`, `argparse`).
- **Perl (Fallback)**: [extract_arcgis_dataset.pl](./scripts/extract_arcgis_dataset.pl)

**Execution**:
```bash
python3 scripts/extract_arcgis_dataset.py \
  --url "https://services.arcgis.com/.../FeatureServer/0" \
  --where "STATUS = 'Active'" \
  --out-prefix "output_dataset"
```

---

## 5. Dual Format Assembly (GeoJSON & CSV)

Always produce both spatial and tabular deliverables:

1. **GeoJSON (`FeatureCollection`)**:
   - Standard format for web maps (MapLibre, Leaflet, Mapbox), QGIS, and spatial operations.
   - Structure:
     ```json
     {
       "type": "FeatureCollection",
       "crs": { "type": "name", "properties": { "name": "urn:ogc:def:crs:OGC:1.3:CRS84" } },
       "features": [ ... ]
     }
     ```
2. **Tabular CSV**:
   - Extract `longitude` and `latitude` into distinct top-level columns:
     ```csv
     objectid,address,city,zip,apn,longitude,latitude
     15001,"116 MAIN ST","SPRINGFIELD",97477,"008-551-18",-122.02237,36.98548
     ```
   - Ensure all string fields containing commas, quotes, or newlines are properly escaped.

---

## 6. Validation & Quality Checks

Run these 3 validation checks on any downloaded dataset:

1. **Record Completeness**:
   Verify that `length(geojson.features) == csv_row_count - 1 == pre_flight_count`.
2. **Null Geometry Check**:
   Ensure zero features have missing coordinates:
   ```bash
   jq '[.features[] | select(.geometry == null or .geometry.coordinates == null)] | length' dataset.geojson
   ```
3. **Bounding Box Sanity Check**:
   Query `returnExtentOnly=true` against the server to verify min/max latitude and longitude match the expected geographic footprint of the target region:
   ```bash
   curl -s "https://<service-url>/FeatureServer/<layer_id>/query?where=1%3D1&outSR=4326&returnExtentOnly=true&f=json"
   ```

---

## 7. Enterprise & Non-OSM Basemap Selection

In many corporate, government, and enterprise environments, public OpenStreetMap tile servers (`tile.openstreetmap.org`) are prohibited due to strict rate limits, User-Agent blocking, or ODbL licensing constraints.

When building map viewers or web applications, use enterprise-ready, keyless, non-OSM basemaps:

| Basemap | Tile URL Pattern | Attribution | Best For |
| :--- | :--- | :--- | :--- |
| **Esri World Street Map** | `https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}` | `Tiles &copy; Esri &mdash; Sources: Esri, TomTom, USGS` | Standard clean street navigation |
| **Esri World Imagery** | `https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}` | `Tiles &copy; Esri &mdash; Maxar, Earthstar, USDA` | High-resolution satellite & aerial imagery |
| **Esri Light Gray Canvas** | `https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}` | `Tiles &copy; Esri &mdash; DeLorme, NAVTEQ` | Neutral, high-contrast point data backdrop |
| **USGS Topo Map** | `https://basemap.nationalmap.gov/arcgis/rest/services/USGSTopo/MapServer/tile/{z}/{y}/{x}` | `USGS The National Map (US Public Domain)` | Topography, elevation contours, public domain |
| **USGS Imagery Only** | `https://basemap.nationalmap.gov/arcgis/rest/services/USGSImageryOnly/MapServer/tile/{z}/{y}/{x}` | `USGS The National Map (US Public Domain)` | Public-domain federal aerial photography |

---

## 8. Interactive WebGL Map Viewer Generation

To provide an immediate, zero-dependency browser preview for users:

1. **Use MapLibre GL JS**:
   - Hardware-accelerated WebGL rendering handles 50,000+ points smoothly without browser lag.
   - Requires only a single CDN CSS and JS include.
2. **Implement a Basemap Switcher**:
   - Add multiple raster sources into the style (e.g. `esri-street`, `esri-imagery`, `esri-gray`, `usgs-topo`).
   - Toggle visibility via `map.setLayoutProperty(layerId, 'visibility', 'visible' | 'none')` without re-loading data.
3. **Handle Local `file://` Protocol Security**:
   - When users double-click an `.html` file locally, browsers restrict `fetch()` due to CORS on the `file://` protocol.
   - Include a fallback file input button (`<input type="file" accept=".geojson,.json">`) using `FileReader.readAsText()` so users can load local files with zero configuration.

See reference template: [map_template.html](./resources/map_template.html)
