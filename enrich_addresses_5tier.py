#!/usr/bin/env python3
"""
Enrich Santa Cruz Address points with full 5-tier PCI condition matching
across all road functional classes (Residential, Arterial, Collector).

5-Tier Pavement Condition Palette:
  Category I - Very Good:       #10b981 (Emerald Green)
  Category II - Good (Non-Load):#84cc16 (Lime Green)
  Category III - Good (Load):   #f59e0b (Amber)
  Category IV - Poor:           #f97316 (Orange)
  Category V - Very Poor:       #ef4444 (Red)
  Other / Unmatched:            #94a3b8 (Slate Gray)
"""

import json
import math
import re
import csv
from collections import defaultdict, Counter

print("=" * 60)
print("Enriching Addresses with Full 5-Tier Road Condition Data")
print("=" * 60)

# 1. Load Road Network and Address Dataset
print("Loading datasets...")
with open('santa_cruz_roads.geojson', 'r', encoding='utf-8') as f:
    road_geojson = json.load(f)
roads = road_geojson['features']

with open('santa_cruz_addresses.geojson', 'r', encoding='utf-8') as f:
    addr_geojson = json.load(f)
addrs = addr_geojson['features']

print(f"Total Roads: {len(roads):,} | Total Addresses: {len(addrs):,}")

# Coordinate conversion to meters at Santa Cruz reference latitude
lat_ref = 36.974
m_per_deg_lat = 110985.0
m_per_deg_lng = 111320.0 * math.cos(math.radians(lat_ref))

def to_meters(lng, lat):
    return (lng * m_per_deg_lng, lat * m_per_deg_lat)

def dist_point_to_segment(px, py, x1, y1, x2, y2):
    dx, dy = x2 - x1, y2 - y1
    if dx == 0 and dy == 0:
        return math.hypot(px - x1, py - y1)
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))

# Suffix and directional normalization
suffix_map = {
    'AV': 'AVE', 'AVE': 'AVE', 'AVENUE': 'AVE',
    'ST': 'ST', 'STREET': 'ST',
    'RD': 'RD', 'ROAD': 'RD',
    'DR': 'DR', 'DRIVE': 'DR',
    'WY': 'WAY', 'WAY': 'WAY',
    'BL': 'BLVD', 'BLVD': 'BLVD', 'BOULEVARD': 'BLVD',
    'CT': 'CT', 'COURT': 'CT',
    'PL': 'PL', 'PLACE': 'PL',
    'LN': 'LN', 'LANE': 'LN',
    'TER': 'TER', 'TERRACE': 'TER',
    'CIR': 'CIR', 'CIRCLE': 'CIR',
    'ALY': 'ALY', 'ALLEY': 'ALY',
    'PKWY': 'PKWY', 'PARKWAY': 'PKWY',
    'HWY': 'HWY', 'HIGHWAY': 'HWY'
}

dir_map = {
    'NORTH': 'N', 'SOUTH': 'S', 'EAST': 'E', 'WEST': 'W',
    'N': 'N', 'S': 'S', 'E': 'E', 'W': 'W'
}

def norm_street(s):
    if not s:
        return ''
    s = s.upper().strip()
    s = re.split(r'[-–(]', s)[0].strip()
    parts = s.split()
    if not parts:
        return ''
    if parts[0] in dir_map:
        parts[0] = dir_map[parts[0]]
    if len(parts) > 1 and parts[-1] in suffix_map:
        parts[-1] = suffix_map[parts[-1]]
    return ' '.join(parts)

# Pre-extract road line segments grouped by normalized road name across ALL functional classes
street_segs = defaultdict(list)
for r in roads:
    props = r['properties']
    raw_name = props.get('RoadName', '')
    name = norm_street(raw_name)
    geom = r.get('geometry')
    if not name or not geom:
        continue
    gtype = geom['type']
    coords = geom['coordinates']
    lines = [coords] if gtype == 'LineString' else coords
    
    road_segs = []
    for line in lines:
        for i in range(len(line) - 1):
            p1 = to_meters(line[i][0], line[i][1])
            p2 = to_meters(line[i+1][0], line[i+1][1])
            road_segs.append((p1[0], p1[1], p2[0], p2[1]))
    street_segs[name].append((props, road_segs))

print(f"Indexed {len(street_segs)} unique street names across all {len(roads)} road segments.")

# Condition palette map
COLOR_MAP = {
    'Category I - Very Good': '#10b981',        # Emerald Green
    'Category II - Good (Non-Load)': '#84cc16',  # Lime Green
    'Category III - Good (Load)': '#f59e0b',     # Amber
    'Category IV - Poor': '#f97316',             # Orange
    'Category V - Very Poor': '#ef4444',         # Red
    'Other': '#94a3b8'                           # Slate Gray
}

# 2. Enrich each address point
stats = Counter()
matched_count = 0
unmatched_count = 0

for a in addrs:
    props = a['properties']
    stname = props.get('STNAME', '').strip().upper()
    stsuffix = props.get('STSUFFIX', '').strip().upper()
    stdir = props.get('STDIR', '').strip().upper()

    candidates = []
    if stdir:
        candidates.append(norm_street(f"{stdir} {stname} {stsuffix}"))
        candidates.append(norm_street(f"{stname} {stsuffix}"))
    else:
        candidates.append(norm_street(f"{stname} {stsuffix}"))
    candidates.append(norm_street(stname))

    matched_candidates = None
    for c in candidates:
        if c in street_segs:
            matched_candidates = street_segs[c]
            break

    if matched_candidates:
        matched_count += 1
        lng, lat = a['geometry']['coordinates']
        px, py = to_meters(lng, lat)
        min_d = float('inf')
        best_props = matched_candidates[0][0]

        for r_props, seg_list in matched_candidates:
            for x1, y1, x2, y2 in seg_list:
                # bounding box quick reject
                if px < min(x1, x2) - 50.0 or px > max(x1, x2) + 50.0 or py < min(y1, y2) - 50.0 or py > max(y1, y2) + 50.0:
                    continue
                d = dist_point_to_segment(px, py, x1, y1, x2, y2)
                if d < min_d:
                    min_d = d
                    best_props = r_props

        # If bounding box rejected all or no segments within 50m, calculate distance to first segment
        if min_d == float('inf'):
            for r_props, seg_list in matched_candidates:
                for x1, y1, x2, y2 in seg_list:
                    d = dist_point_to_segment(px, py, x1, y1, x2, y2)
                    if d < min_d:
                        min_d = d
                        best_props = r_props

        pci_cond = best_props.get('PCICONDITI', 'Unknown')
        pci_score = best_props.get('CurrentPCI')
        road_name = best_props.get('RoadName', '')
        road_func = best_props.get('FUNCTIONAL', 'Unknown')

        props['MatchedRoad'] = road_name
        props['RoadFunction'] = road_func
        props['RoadPCI'] = pci_score
        props['RoadCondition'] = pci_cond
        props['PavementStatus'] = pci_cond
        props['DistanceToRoadM'] = round(min_d, 2) if min_d != float('inf') else None
        props['PavementColor'] = COLOR_MAP.get(pci_cond, '#94a3b8')
        stats[pci_cond] += 1
    else:
        unmatched_count += 1
        props['MatchedRoad'] = 'N/A'
        props['RoadFunction'] = 'Unmatched / Non-City'
        props['RoadPCI'] = None
        props['RoadCondition'] = 'N/A'
        props['PavementStatus'] = 'Other'
        props['DistanceToRoadM'] = None
        props['PavementColor'] = '#94a3b8'
        stats['Other'] += 1

print("\n" + "=" * 60)
print(f"Enrichment Complete: {matched_count:,} Matched ({matched_count/len(addrs)*100:.1f}%), {unmatched_count:,} Unmatched ({unmatched_count/len(addrs)*100:.1f}%)")
print("=" * 60)
print("Full 5-Tier Condition Breakdown for Addresses:")
tier_order = [
    'Category I - Very Good',
    'Category II - Good (Non-Load)',
    'Category III - Good (Load)',
    'Category IV - Poor',
    'Category V - Very Poor',
    'Other'
]
for tier in tier_order:
    cnt = stats[tier]
    color = COLOR_MAP[tier]
    pct = (cnt / len(addrs)) * 100
    print(f"  {tier:<32} : {cnt:>6,} ({pct:>5.1f}%)  [Color: {color}]")

# 3. Write enriched GeoJSON
print("\nSaving enriched GeoJSON to santa_cruz_addresses.geojson...")
with open('santa_cruz_addresses.geojson', 'w', encoding='utf-8') as f:
    json.dump(addr_geojson, f)

# 4. Write enriched CSV
print("Saving enriched CSV to santa_cruz_addresses.csv...")
fieldnames = list(addrs[0]['properties'].keys()) + ['longitude', 'latitude']
with open('santa_cruz_addresses.csv', 'w', newline='', encoding='utf-8') as f:
    writer = csv.DictWriter(f, fieldnames=fieldnames)
    writer.writeheader()
    for a in addrs:
        row = dict(a['properties'])
        coords = a.get('geometry', {}).get('coordinates', [None, None])
        row['longitude'] = coords[0]
        row['latitude'] = coords[1]
        writer.writerow(row)

print("Files successfully updated!")
