# Technical Report & How-To Guide: Municipal Address Dataset Extraction

**Project**: City of Santa Cruz Address Mapping & Geospatial Pipeline  
**Target Region**: City of Santa Cruz, California (Incorporated Municipal Bounds)  
**Author**: Data & Geospatial Engineering  
**Date**: October 2026  
**Status**: Completed & Production-Ready  

---

## Executive Summary

This report outlines the step-by-step methodology used to locate, extract, transform, and visualize the complete address dataset for the **City of Santa Cruz, California**. 

Through automated queries against the City’s authoritative ArcGIS REST services, **31,077 municipal address records** were extracted, re-projected from local State Plane coordinates to standard WGS 84 (`EPSG:4326`), validated, and compiled into **GeoJSON**, **flat CSV**, and an **interactive WebGL map viewer**.

---

## 1. Source Discovery & Evaluation

To ensure data integrity, legal compliance, and spatial accuracy, official municipal sources were evaluated over third-party scrapers:

1. **Evaluated Sources**:
   - **Santa Cruz County GIS**: Maintained at the county level; includes rural and unincorporated parcels, but lacks city-specific municipal boundary filtering on current endpoints.
   - **City of Santa Cruz GIS (cruzgis)**: The authoritative municipal repository maintained by the City of Santa Cruz Information Technology / GIS division.
2. **Identified Endpoint**:
   - **Service Name**: `Addresses` (Feature Layer 1)
   - **REST Endpoint**:
     `https://services5.arcgis.com/RjgxPpXv8MHiv19f/arcgis/rest/services/Addresses/FeatureServer/1`
   - **Web Catalog**: [City of Santa Cruz cruzMap / GeoHub](https://data1-cruzgis.opendata.arcgis.com/datasets/cruzgis::addresses/about)

---

## 2. Schema Inspection & Spatial Filtering

Before extracting data, the layer metadata was inspected via the ArcGIS REST API (`?f=json`) to determine record caps, spatial projections, and domain values.

### Key Findings:
- **Total Records in Database**: `46,968` addresses (includes extraterritorial service areas such as Capitola and unincorporated urban pockets).
- **Municipal Boundary Filter**: The field `SCCityLMT` ("Santa Cruz City Limit") flags addresses strictly within the incorporated municipal boundary.
  - Querying `SCCityLMT = 'Yes'` yields exactly **31,077 addresses**.
- **Coordinate Reference System (CRS)**:
  - **Native**: California State Plane Zone 3 (NAD83 / `EPSG:2227`, US survey feet).
  - **Target**: WGS 84 (`EPSG:4326`), decimal degrees.
  - *Solution*: Leveraged server-side on-the-fly reprojection using the REST parameter `outSR=4326`.
- **Transfer Limits**:
  - `maxRecordCount`: `2,000` features per query.
  - `supportsPagination`: `true`.

---

## 3. End-to-End Extraction Workflow

The automated extraction was implemented in a resilient batching pipeline (`download_dataset.pl`):

```
[Query Layer Metadata & Count]
              │
              ▼
[Calculate Batch Slices (2,000 / chunk)]
              │
              ▼
[Query ArcGIS REST API with outSR=4326 & orderByFields=OBJECTID ASC]
              │
              ├─────► (More batches remaining?) ──► [Next Offset]
              │
              ▼ (Complete)
[Merge into GeoJSON FeatureCollection (31,077 features)]
              │
              ▼
[Extract Attributes & Coordinates to Flat CSV]
              │
              ▼
[Deploy Local WebGL Map Viewer (map.html)]
```

### Step-by-Step Implementation:

1. **Count Verification**:
   Sent an initial pre-flight check to verify feature totals without transferring payload:
   ```bash
   curl -s "https://services5.arcgis.com/RjgxPpXv8MHiv19f/arcgis/rest/services/Addresses/FeatureServer/1/query?where=SCCityLMT%3D%27Yes%27&returnCountOnly=true&f=json"
   # Returned: {"count": 31077}
   ```

2. **Paginated Batch Retrieval**:
   Looped through 16 consecutive batches of 2,000 records using:
   - `where=SCCityLMT='Yes'` (city limits only)
   - `outSR=4326` (direct WGS84 coordinates)
   - `orderByFields=OBJECTID ASC` (deterministic paging to prevent missing/duplicate points)
   - `resultOffset=<0, 2000, 4000, ...>`
   - `resultRecordCount=2000`
   - `f=geojson`

3. **GeoJSON Generation**:
   Combined all 16 batches into a single standard `FeatureCollection` saved as `santa_cruz_addresses.geojson` (~12.6 MB).

4. **CSV Tabular Export**:
   Parsed each feature's geometry `coordinates: [lon, lat]` and attribute table into `santa_cruz_addresses.csv` (~4.6 MB) with standard CSV escaping.

---

## 4. Dataset Schema & Deliverables

### File Deliverables

| Deliverable | Format | Records | File Size | Primary Use Case |
| :--- | :--- | :--- | :--- | :--- |
| **`santa_cruz_addresses.geojson`** | GeoJSON | 31,077 | ~12.6 MB | Web mapping, GIS analysis, spatial joins |
| **`santa_cruz_addresses.csv`** | CSV | 31,077 | ~4.6 MB | Spreadsheets, SQL databases, Python/Pandas |
| **`map.html`** | HTML5/WebGL | 31,077 | ~9.5 KB | Instant browser exploration & address search |
| **`download_dataset.pl`** | Perl script | N/A | ~3.8 KB | One-click automated data synchronization |

### Data Dictionary

| Attribute | Type | Description | Sample Value |
| :--- | :--- | :--- | :--- |
| `objectid` | Integer | System unique row identifier | `15001` |
| `address` | String | Complete postal address label | `116 GRANT ST` |
| `street_number` | Number | House or building number | `116` |
| `street_name` | String | Base street name | `GRANT` |
| `street_suffix` | String | Street type abbreviation | `ST` |
| `unit` | String | Secondary unit / apartment number | `APT 4` |
| `zip5` / `zip4` | Number | USPS 5-digit and +4 ZIP codes | `95060` / `2969` |
| `apn` | String | Assessor Parcel Number | `008-551-18` |
| `city_limit` | String | Incorporated status | `Yes` |
| `eplunid` | String | Municipal Land Use Address ID | `ADR-016773` |
| `latitude` / `longitude` | Float | Geographic coordinates (WGS84) | `36.98548`, `-122.02237` |

---

## 5. How to Reproduce or Update

To re-run the pipeline or schedule regular data updates:

```bash
# Clone or navigate to the geospatial workspace
cd /path/to/geospatial

# Run the automated retrieval script
perl download_dataset.pl
```

### Loading in Python (GeoPandas)
```python
import geopandas as gpd

# Load spatial dataset
gdf = gpd.read_file("santa_cruz_addresses.geojson")
print(f"Total addresses: {len(gdf)}")

# Filter addresses by postal code
westside = gdf[gdf["zip5"] == 95060]
```

### Loading in QGIS / Desktop GIS
- Drag and drop `santa_cruz_addresses.geojson` directly onto the QGIS workspace.
- The layer will automatically render at its true geographic position over any standard basemap (OpenStreetMap, Google Satellite, CartoDB).
