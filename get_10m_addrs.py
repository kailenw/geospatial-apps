import json, math

with open('santa_cruz_addresses.geojson') as f:
    addr_data = json.load(f)

with open('santa_cruz_roads.geojson') as f:
    road_data = json.load(f)

lat_ref = 36.974
m_per_deg_lat = 110985.0
m_per_deg_lng = 111320.0 * math.cos(math.radians(lat_ref))

def to_meters(lng, lat):
    return (lng * m_per_deg_lng, lat * m_per_deg_lat)

def dist_point_to_segment(px, py, x1, y1, x2, y2):
    dx, dy = x2 - x1, y2 - y1
    if dx == 0 and dy == 0: return math.hypot(px - x1, py - y1)
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))

poor_roads = [r for r in road_data['features'] if r['properties'].get('PCICONDITI') in ['Category IV - Poor', 'Category V - Very Poor']]

segs = []
for feat in poor_roads:
    props = feat['properties']
    gtype = feat['geometry']['type']
    coords = feat['geometry']['coordinates']
    lines = [coords] if gtype == 'LineString' else coords
    for line in lines:
        for i in range(len(line) - 1):
            p1 = to_meters(line[i][0], line[i][1])
            p2 = to_meters(line[i+1][0], line[i+1][1])
            segs.append((p1[0], p1[1], p2[0], p2[1], props))

results = []
for a in addr_data['features']:
    lng, lat = a['geometry']['coordinates']
    px, py = to_meters(lng, lat)
    min_d = 999999.0
    best_props = None
    for x1, y1, x2, y2, props in segs:
        # bounding box quick reject
        if px < min(x1, x2) - 10.0 or px > max(x1, x2) + 10.0 or py < min(y1, y2) - 10.0 or py > max(y1, y2) + 10.0:
            continue
        d = dist_point_to_segment(px, py, x1, y1, x2, y2)
        if d < min_d:
            min_d = d
            best_props = props
    if min_d <= 10.0:
        results.append((a['properties'], min_d, best_props))

results.sort(key=lambda x: x[1])
print(f"Total addresses <= 10m: {len(results)}")
for ap, d, rp in results:
    print(f"Address: {ap.get('Address')} | APN: {ap.get('APN')} | Dist: {d:.2f}m | Road: {rp.get('RoadName')} | Cond: {rp.get('PCICONDITI')} | Func: {rp.get('FUNCTIONAL')}")
