#!/usr/bin/env python3
"""
Extract US Census Bureau ACS Median Household Income by Census Tract for Santa Cruz County.
Authoritative source: US Census Bureau ACS 5-Year Estimates FeatureServer.
Enriches features with income categories and 5-tier color styling matching road condition scheme:
  Tier I - Very High (> $140k):   #10b981 (Emerald Green)
  Tier II - High ($115k - $140k): #84cc16 (Lime Green)
  Tier III - Moderate ($95k - $115k): #f59e0b (Amber)
  Tier IV - Low ($75k - $95k):    #f97316 (Orange)
  Tier V - Very Low (< $75k):     #ef4444 (Red)
  No Data:                        #94a3b8 (Slate Gray)
Exports:
  - santa_cruz_census_tracts_income.geojson
  - santa_cruz_census_tracts_income.csv
"""

import sys
import ssl
import json
import csv
import urllib.request
import urllib.parse

FEATURE_SERVER_URL = "https://services.arcgis.com/P3ePLMYs2RVChkJx/arcgis/rest/services/ACS_Median_Income_by_Race_and_Age_Selp_Emp_Boundaries/FeatureServer/2/query"
WHERE_CLAUSE = "County = 'Santa Cruz County' AND State = 'California'"
OUT_GEOJSON = "santa_cruz_census_tracts_income.geojson"
OUT_CSV = "santa_cruz_census_tracts_income.csv"

def get_income_tier_info(income):
    if income is None or income < 0:
        return {
            'tier': 'No Data',
            'color': '#94a3b8',
            'label': 'No Data Available'
        }
    if income >= 140000:
        return {
            'tier': 'Tier I - Very High (> $140k)',
            'color': '#10b981',
            'label': 'Very High (> $140k)'
        }
    elif income >= 115000:
        return {
            'tier': 'Tier II - High ($115k - $140k)',
            'color': '#84cc16',
            'label': 'High ($115k - $140k)'
        }
    elif income >= 95000:
        return {
            'tier': 'Tier III - Moderate ($95k - $115k)',
            'color': '#f59e0b',
            'label': 'Moderate ($95k - $115k)'
        }
    elif income >= 75000:
        return {
            'tier': 'Tier IV - Low ($75k - $95k)',
            'color': '#f97316',
            'label': 'Low ($75k - $95k)'
        }
    else:
        return {
            'tier': 'Tier V - Very Low (< $75k)',
            'color': '#ef4444',
            'label': 'Very Low (< $75k)'
        }

def compute_centroid(geom):
    """Compute approximate [lng, lat] centroid of polygon/multipolygon."""
    pts = []
    def extract_pts(coords):
        if not coords:
            return
        if isinstance(coords[0], (int, float)):
            pts.append((coords[0], coords[1]))
        else:
            for sub in coords:
                extract_pts(sub)
    if geom and 'coordinates' in geom:
        extract_pts(geom['coordinates'])
    if pts:
        avg_x = sum(p[0] for p in pts) / len(pts)
        avg_y = sum(p[1] for p in pts) / len(pts)
        return round(avg_x, 6), round(avg_y, 6)
    return None, None

def main():
    ctx = ssl._create_unverified_context()
    print("=" * 60)
    print("Extracting US Census ACS Median Income Tracts for Santa Cruz")
    print("=" * 60)

    # 1. Pre-flight count
    count_params = {
        'where': WHERE_CLAUSE,
        'returnCountOnly': 'true',
        'f': 'json'
    }
    count_url = f"{FEATURE_SERVER_URL}?{urllib.parse.urlencode(count_params)}"
    req = urllib.request.Request(count_url, headers={'User-Agent': 'GeospatialSkill/1.0'})
    with urllib.request.urlopen(req, context=ctx) as resp:
        meta = json.loads(resp.read().decode('utf-8'))
        total_count = meta.get('count', 0)
    print(f"Pre-flight record count: {total_count}")

    # 2. Paginated extraction
    features = []
    offset = 0
    batch_size = 50

    while offset < total_count or total_count == 0:
        query_params = {
            'where': WHERE_CLAUSE,
            'outFields': '*',
            'outSR': '4326',
            'orderByFields': 'OBJECTID ASC',
            'resultOffset': str(offset),
            'resultRecordCount': str(batch_size),
            'f': 'geojson'
        }
        url = f"{FEATURE_SERVER_URL}?{urllib.parse.urlencode(query_params)}"
        req = urllib.request.Request(url, headers={'User-Agent': 'GeospatialSkill/1.0'})
        with urllib.request.urlopen(req, context=ctx) as resp:
            data = json.loads(resp.read().decode('utf-8'))
        batch = data.get('features', [])
        if not batch:
            break
        features.extend(batch)
        print(f"  Fetched batch: {len(batch)} records (Total so far: {len(features)})")
        offset += len(batch)
        if len(batch) < batch_size:
            break

    print(f"Extraction complete. Total features retrieved: {len(features)}")

    # 3. Process and enrich features
    enriched_features = []
    csv_rows = []

    tier_counts = {}

    for f in features:
        props = f.get('properties', {})
        geom = f.get('geometry')

        income = props.get('B19049_001E')
        moe = props.get('B19049_001M')
        households = props.get('B19053_001E')
        self_emp = props.get('B19053_002E')
        pct_self_emp = props.get('B19053_calc_pctSelfempE')

        tier_info = get_income_tier_info(income)
        tier_counts[tier_info['tier']] = tier_counts.get(tier_info['tier'], 0) + 1

        formatted_income = f"${income:,.0f}" if (income is not None and income >= 0) else "N/A"
        formatted_moe = f"±${moe:,.0f}" if (moe is not None and moe >= 0) else "N/A"

        # Update properties with clean standardized fields
        props['TractName'] = props.get('NAME', '')
        props['GEOID'] = props.get('GEOID', '')
        props['MedianHouseholdIncome'] = income
        props['MedianIncomeFormatted'] = formatted_income
        props['IncomeMarginOfError'] = moe
        props['IncomeMOEFormatted'] = formatted_moe
        props['IncomeCategory'] = tier_info['tier']
        props['IncomeLabel'] = tier_info['label']
        props['IncomeColor'] = tier_info['color']
        props['FillColor'] = tier_info['color']
        props['TotalHouseholds'] = households
        props['SelfEmployedHouseholds'] = self_emp
        props['PctSelfEmployed'] = pct_self_emp
        props['County'] = props.get('County', 'Santa Cruz County')
        props['State'] = props.get('State', 'California')

        enriched_features.append(f)

        # Tabular CSV row
        lng, lat = compute_centroid(geom)
        csv_rows.append({
            'OBJECTID': props.get('OBJECTID'),
            'GEOID': props.get('GEOID'),
            'TractName': props.get('TractName'),
            'County': props.get('County'),
            'State': props.get('State'),
            'MedianHouseholdIncome': income if income is not None else '',
            'MedianIncomeFormatted': formatted_income,
            'IncomeMarginOfError': moe if moe is not None else '',
            'IncomeMOEFormatted': formatted_moe,
            'IncomeCategory': tier_info['tier'],
            'IncomeColor': tier_info['color'],
            'TotalHouseholds': households if households is not None else '',
            'SelfEmployedHouseholds': self_emp if self_emp is not None else '',
            'PctSelfEmployed': pct_self_emp if pct_self_emp is not None else '',
            'LandAreaSqM': props.get('ALAND'),
            'WaterAreaSqM': props.get('AWATER'),
            'CentroidLongitude': lng if lng is not None else '',
            'CentroidLatitude': lat if lat is not None else ''
        })

    # 4. Save GeoJSON
    geojson_out = {
        "type": "FeatureCollection",
        "name": "Santa Cruz County Census Tracts Median Household Income",
        "crs": {
            "type": "name",
            "properties": {
                "name": "urn:ogc:def:crs:OGC:1.3:CRS84"
            }
        },
        "features": enriched_features
    }

    with open(OUT_GEOJSON, 'w', encoding='utf-8') as f:
        json.dump(geojson_out, f, indent=2)
    print(f"Saved GeoJSON to {OUT_GEOJSON} ({len(enriched_features)} features)")

    # 5. Save CSV
    if csv_rows:
        fieldnames = list(csv_rows[0].keys())
        with open(OUT_CSV, 'w', encoding='utf-8', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(csv_rows)
        print(f"Saved CSV to {OUT_CSV} ({len(csv_rows)} rows)")

    # Summary
    print("\nIncome Tier Breakdown (matching Road Condition 5-step palette):")
    for tier, count in sorted(tier_counts.items()):
        color = get_income_tier_info(150000 if 'Very High' in tier else 120000 if 'High' in tier else 100000 if 'Moderate' in tier else 50000 if 'Very Low' in tier else 80000 if 'Low' in tier else None)['color']
        print(f"  {tier:<35} : {count:>2} tracts  [Color: {color}]")

if __name__ == '__main__':
    main()
