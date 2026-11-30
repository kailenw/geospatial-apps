# City of Santa Cruz — Geospatial Address Dataset

This directory contains the complete geospatial dataset of addresses for the **City of Santa Cruz, California**, retrieved directly from the official City of Santa Cruz Geographic Information Systems (GIS) repository (**cruzgis**).

---

## 📁 Included Files

| File | Size | Description |
| :--- | :--- | :--- |
| **[`santa_cruz_addresses.geojson`](file:///Users/wwright/Downloads/geospatial/santa_cruz_addresses.geojson)** | ~12.6 MB | Standard GeoJSON FeatureCollection in **WGS 84 (EPSG:4326)** containing **31,077** address points strictly within Santa Cruz city limits (`SCCityLMT = 'Yes'`). |
| **[`santa_cruz_addresses.csv`](file:///Users/wwright/Downloads/geospatial/santa_cruz_addresses.csv)** | ~4.6 MB | Flat CSV containing **31,077** address records with explicit `latitude` and `longitude` coordinate columns. |
| **[`santa_cruz_roads.geojson`](file:///Users/wwright/Downloads/geospatial/santa_cruz_roads.geojson)** | ~870 KB | Standard GeoJSON FeatureCollection in **WGS 84 (EPSG:4326)** containing **1,016** road centerlines with classifications and pavement condition metrics. |
| **[`santa_cruz_roads.csv`](file:///Users/wwright/Downloads/geospatial/santa_cruz_roads.csv)** | ~340 KB | Flat CSV of **1,016** street segments with representative coordinates, WKT geometries, cross streets, and functional class. |
| **[`map.html`](file:///Users/wwright/Downloads/geospatial/map.html)** | ~27 KB | Interactive Web GIS application with multi-layer upload, layer reordering (drag & drop), opacity sliders, color pickers, and non-OSM basemaps. |
| **[`extract_arcgis_dataset.py`](file:///Users/wwright/Downloads/geospatial/extract_arcgis_dataset.py)** | ~5.8 KB | Universal Python script to extract any ArcGIS layer to WGS84 GeoJSON and CSV. |

---

## 🗺️ Quick Interactive Map

To view and explore all 31,077 addresses immediately on a map:
1. Open **[`map.html`](file:///Users/wwright/Downloads/geospatial/map.html)** in your web browser.
2. If your browser restricts local file fetching over `file://`, use the **Select santa_cruz_addresses.geojson** button in the top-left panel or run a quick local HTTP server:
   ```bash
   python3 -m http.server 8000
   ```
   and navigate to `http://localhost:8000/map.html`.

---

## 📊 Dataset Schema & Attributes

| Field Name | Type | Description | Example |
| :--- | :--- | :--- | :--- |
| `objectid` | Integer | System unique feature identifier | `15001` |
| `address` | String | Full street address string | `116 GRANT ST` |
| `street_number` | Number | House/building number | `116` |
| `street_name` | String | Primary street name | `GRANT` |
| `street_suffix` | String | Street suffix / type | `ST` |
| `unit` | String | Unit, suite, or apartment identifier | `APT 2` |
| `no_mail` | String | Postal delivery classification | `No Mail Receptacle` |
| `zip5` | Integer | 5-digit US Postal ZIP code | `95060` |
| `zip4` | Integer | 4-digit ZIP code extension | `2969` |
| `apn` | String | Assessor Parcel Number (formatted with dashes) | `008-551-18` |
| `apn_no_dash` | String | Assessor Parcel Number (unformatted) | `00855118` |
| `full_address_site2` | String | City, State, and ZIP string | `SANTA CRUZ, CA. 95060` |
| `city_limit` | String | Indicates whether the point is within city limits | `Yes` |
| `eplunid` | String | City Land Use / Address Record ID | `ADR-016773` |
| `longitude` | Float | Longitude in decimal degrees (EPSG:4326) | `-122.02237` |
| `latitude` | Float | Latitude in decimal degrees (EPSG:4326) | `36.98548` |

---

## 🌐 Spatial Reference & Bounding Box

- **Coordinate System**: WGS 84 (EPSG:4326 / CRS84)
- **Geometry Type**: Point (`[longitude, latitude]`)
- **Geographic Extent**:
  - **West (Min Longitude)**: `-122.10662°`
  - **East (Max Longitude)**: `-121.98710°`
  - **South (Min Latitude)**: `36.94861°`
  - **North (Max Latitude)**: `37.00359°`

---

## 🔍 Upstream Source & Provenance

- **Publishing Agency**: City of Santa Cruz, Information Technology / GIS Division
- **Data Portal**: [City of Santa Cruz cruzMap / GeoHub](https://data1-cruzgis.opendata.arcgis.com/datasets/cruzgis::addresses/about)
- **Live ArcGIS REST Service**: `https://services5.arcgis.com/RjgxPpXv8MHiv19f/arcgis/rest/services/Addresses/FeatureServer/1`
- **Total Addresses in City GIS**: 46,968 total addresses (31,077 within the incorporated City Limits; 15,891 in surrounding urban utility / sphere-of-influence areas).

---

## 🛠️ Usage in GIS & Python

### Python (GeoPandas)
```python
import geopandas as gpd

# Load GeoJSON
gdf = gpd.read_file("santa_cruz_addresses.geojson")
print(f"Loaded {len(gdf)} addresses.")
print(gdf.head())

# Filter for a specific street or ZIP
downtown = gdf[gdf["zip5"] == 95060]
```

### QGIS
1. Open QGIS.
2. Drag and drop `santa_cruz_addresses.geojson` directly into the map canvas or use **Layer > Add Layer > Add Vector Layer**.
3. Point symbology will automatically project onto OpenStreetMap or Google Satellite basemaps in EPSG:4326 or EPSG:3857.
