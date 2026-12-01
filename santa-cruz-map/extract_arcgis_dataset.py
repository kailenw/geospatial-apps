#!/usr/bin/env python3
"""
ArcGIS FeatureServer Layer Extractor (Python Standard Library)

Extracts features from any public ArcGIS FeatureServer or MapServer layer,
handles server pagination, requests dynamic WGS84 (EPSG:4326) reprojection,
and exports directly into standard GeoJSON and flat CSV formats.

Usage:
    python3 extract_arcgis_dataset.py --url "https://services.arcgis.com/.../FeatureServer/0" --out-prefix "my_dataset"
"""

import argparse
import csv
import json
import ssl
import sys
import urllib.parse
import urllib.request

# Create SSL context compatible with macOS system cert stores
try:
    ssl_context = ssl.create_default_context()
    ssl_context.check_hostname = False
    ssl_context.verify_mode = ssl.CERT_NONE
except Exception:
    ssl_context = ssl._create_unverified_context()


def fetch_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "GeospatialDataExtractor/1.0"})
    try:
        with urllib.request.urlopen(req, context=ssl_context) as resp:
            data = resp.read().decode("utf-8")
            return json.loads(data)
    except Exception as exc:
        sys.exit(f"HTTP request error fetching {url}: {exc}")


def coords_to_wkt(geom: dict) -> str:
    """Converts a GeoJSON geometry dictionary to Well-Known Text (WKT)."""
    if not geom:
        return ""
    gtype = geom.get("type", "")
    coords = geom.get("coordinates", [])
    if not coords:
        return ""
    try:
        if gtype == "Point":
            return f"POINT ({coords[0]} {coords[1]})"
        elif gtype == "MultiPoint":
            pts = ", ".join(f"{c[0]} {c[1]}" for c in coords)
            return f"MULTIPOINT ({pts})"
        elif gtype == "LineString":
            pts = ", ".join(f"{c[0]} {c[1]}" for c in coords)
            return f"LINESTRING ({pts})"
        elif gtype == "MultiLineString":
            lines = ", ".join("(" + ", ".join(f"{c[0]} {c[1]}" for c in line) + ")" for line in coords)
            return f"MULTILINESTRING ({lines})"
        elif gtype == "Polygon":
            rings = ", ".join("(" + ", ".join(f"{c[0]} {c[1]}" for c in ring) + ")" for ring in coords)
            return f"POLYGON ({rings})"
        elif gtype == "MultiPolygon":
            polys = ", ".join(
                "(" + ", ".join("(" + ", ".join(f"{c[0]} {c[1]}" for c in ring) + ")" for ring in poly) + ")"
                for poly in coords
            )
            return f"MULTIPOLYGON ({polys})"
    except Exception:
        pass
    return json.dumps(geom)


def extract_representative_point(geom: dict):
    """Extracts a representative scalar (lon, lat) tuple from any geometry."""
    if not geom or not geom.get("coordinates"):
        return "", ""
    gtype = geom.get("type", "")
    coords = geom.get("coordinates")
    try:
        if gtype == "Point":
            return coords[0], coords[1]
        elif gtype in ("LineString", "MultiPoint"):
            return coords[0][0], coords[0][1]
        elif gtype in ("MultiLineString", "Polygon"):
            return coords[0][0][0], coords[0][0][1]
        elif gtype == "MultiPolygon":
            return coords[0][0][0][0], coords[0][0][0][1]
    except Exception:
        pass
    return "", ""


def main():
    parser = argparse.ArgumentParser(description="Extract ArcGIS layer to WGS84 GeoJSON and CSV.")
    parser.add_argument("--url", required=True, help="ArcGIS FeatureServer or MapServer layer URL")
    parser.add_argument("--where", default="1=1", help="SQL WHERE clause (default: '1=1')")
    parser.add_argument("--out-prefix", default="dataset", help="Output file prefix (default: 'dataset')")
    parser.add_argument("--chunk-size", type=int, default=0, help="Override batch record size")
    args = parser.parse_args()

    layer_url = args.url.rstrip("/")
    if layer_url.endswith("/query"):
        layer_url = layer_url[:-6]
    query_url = f"{layer_url}/query"

    print("=== ArcGIS Geospatial Dataset Extractor (Python) ===")
    print(f"Layer URL: {layer_url}")
    print(f"Filter:    {args.where}")

    # 1. Layer metadata probe
    print("\n[1/5] Inspecting layer metadata...")
    meta = fetch_json(f"{layer_url}?f=json")
    if "error" in meta:
        sys.exit(f"ArcGIS metadata error: {meta['error']}")

    layer_name = meta.get("name", "Features")
    max_records = args.chunk_size or meta.get("maxRecordCount", 1000)
    oid_field = meta.get("objectIdFieldName", "OBJECTID")
    geom_type = meta.get("geometryType", "Unknown")
    print(f"  Layer Name:       {layer_name}")
    print(f"  Geometry Type:    {geom_type}")
    print(f"  Batch Limit:      {max_records}")
    print(f"  Primary Key:      {oid_field}")

    # 2. Pre-flight count query
    print("\n[2/5] Checking total matching record count...")
    encoded_where = urllib.parse.quote(args.where)
    count_data = fetch_json(f"{query_url}?where={encoded_where}&returnCountOnly=true&f=json")
    total_records = count_data.get("count", 0)
    print(f"  Total records to extract: {total_records}")

    if total_records == 0:
        print("No records found matching criteria. Exiting.")
        return

    # 3. Batch extraction
    print(f"\n[3/5] Extracting records in batches of {max_records} (WGS84 EPSG:4326)...")
    all_features = []
    offset = 0
    batch_num = 1

    while offset < total_records:
        params = {
            "where": args.where,
            "outFields": "*",
            "outSR": "4326",
            "orderByFields": f"{oid_field} ASC",
            "resultOffset": offset,
            "resultRecordCount": max_records,
            "f": "geojson",
        }
        batch_url = f"{query_url}?{urllib.parse.urlencode(params)}"
        batch_json = fetch_json(batch_url)
        features = batch_json.get("features", [])
        batch_count = len(features)

        all_features.extend(features)
        print(f"  Batch {batch_num:3d}: fetched {batch_count:5d} features (offset {offset:6d} / {total_records:6d})")

        if batch_count == 0:
            break
        offset += batch_count
        batch_num += 1

    actual_count = len(all_features)
    print(f"Downloaded {actual_count} total features.")

    # 4. Save GeoJSON
    geojson_path = f"{args.out_prefix}.geojson"
    print(f"\n[4/5] Saving GeoJSON to {geojson_path}...")
    fc = {
        "type": "FeatureCollection",
        "name": layer_name,
        "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:OGC:1.3:CRS84"}},
        "features": all_features,
    }
    with open(geojson_path, "w", encoding="utf-8") as f:
        json.dump(fc, f)
    print(f"  GeoJSON complete: {geojson_path}")

    # 5. Save CSV
    csv_path = f"{args.out_prefix}.csv"
    print(f"\n[5/5] Flattening attributes to CSV ({csv_path})...")
    field_set = set()
    for feat in all_features:
        field_set.update(feat.get("properties", {}).keys())
    field_names = sorted(field_set)
    headers = field_names + ["geometry_type", "rep_longitude", "rep_latitude", "geometry_wkt"]

    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(headers)
        for feat in all_features:
            props = feat.get("properties", {})
            geom = feat.get("geometry", {})
            gtype = geom.get("type", "") if geom else ""
            lon, lat = extract_representative_point(geom)
            wkt = coords_to_wkt(geom)

            row = [props.get(k, "") for k in field_names] + [gtype, lon, lat, wkt]
            writer.writerow(row)

    print(f"  CSV complete: {csv_path}")
    print("\nExtraction and conversion complete!")


if __name__ == "__main__":
    main()
