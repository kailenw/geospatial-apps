#!/usr/bin/env python3
"""Local HTTP server and API proxy for the San Jose Stream Gauge & Webcam Dashboard.

Proxies live telemetry from Santa Clara Valley Water District (alertdata.valleywater.org),
webcams from valleywateralert.org, and Santa Cruz County gauges from USGS Water Services,
serving the interactive dashboard at http://localhost:8765/.
"""

from __future__ import annotations

import argparse
import datetime as dt
import html as html_lib
import http.server
import json
import os
import re
import socketserver
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DASHBOARD_HTML = BASE_DIR / "san_jose_stream_dashboard.html"
SANTA_CRUZ_HTML = BASE_DIR / "santa_cruz_stream_dashboard.html"
SONOMA_HTML = BASE_DIR / "sonoma_stream_dashboard.html"
VALLEY_WATER_API = "https://alertdata.valleywater.org"
VALLEY_WATER_WEBCAM_BASE = "https://valleywateralert.org"
USGS_IV_API = "https://waterservices.usgs.gov/nwis/iv/"
NWPS_API = "https://api.water.noaa.gov/nwps/v1"
COOPS_API = "https://api.tidesandcurrents.noaa.gov/api/prod/datagetter"
NDBC_BASE = "https://www.ndbc.noaa.gov/data/realtime2"
OPEN_METEO_MARINE = "https://marine-api.open-meteo.com/v1/marine"
USER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"

# Simple in-memory TTL cache to keep UI snappy and avoid hammering upstream APIs.
_CACHE: dict[str, tuple[float, bytes, str]] = {}


def fetch_url(url: str, timeout: int = 15, ttl: int = 45) -> tuple[bytes, str]:
    """Fetch a URL with User-Agent header and optional in-memory TTL cache."""
    now = time.time()
    if ttl > 0 and url in _CACHE:
        cached_at, payload, ctype = _CACHE[url]
        if now - cached_at < ttl:
            return payload, ctype

    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        payload = resp.read()
        ctype = resp.headers.get("Content-Type", "application/octet-stream")
        if ttl > 0:
            _CACHE[url] = (now, payload, ctype)
        return payload, ctype


def parse_webcam_page(cid: str) -> dict:
    """Fetch Valley Water webcam page for cid and extract latest + recent frame URLs."""
    page_url = f"{VALLEY_WATER_WEBCAM_BASE}/scvwd/webcams/site.php?cid={urllib.parse.quote(cid)}"
    raw, _ = fetch_url(page_url, timeout=15, ttl=30)
    text = raw.decode("utf-8", errors="ignore")

    title_match = re.search(r"<title>(.*?)</title>", text, re.I | re.S)
    title = html_lib.unescape(title_match.group(1)).strip() if title_match else f"Camera {cid}"

    # Extract webcam image paths like /images/temp/webcams/9029/2026/11/9029_261118163000.jpg
    img_matches = re.findall(r"(/images/temp/webcams/[^\s\"'<>]+\.(?:jpg|jpeg|png))", text, re.I)
    # Preserve order while deduplicating
    seen = set()
    frames = []
    for path in img_matches:
        if path not in seen:
            seen.add(path)
            frames.append(path)

    latest_path = frames[0] if frames else None
    return {
        "cameraId": cid,
        "title": title,
        "pageUrl": page_url,
        "latestPath": latest_path,
        "latestProxyUrl": f"/api/webcam_img?path={urllib.parse.quote(latest_path)}" if latest_path else None,
        "frames": [
            {
                "path": p,
                "proxyUrl": f"/api/webcam_img?path={urllib.parse.quote(p)}",
                "filename": os.path.basename(p),
            }
            for p in frames[:24]
        ],
    }


def fetch_santa_cruz_usgs() -> dict:
    """Fetch live stream stage (00065) and discharge (00060) for Santa Cruz County (FIPS 06087)."""
    url = (
        f"{USGS_IV_API}?format=json&countyCd=06087"
        "&parameterCd=00065,00060&siteStatus=active"
    )
    raw, _ = fetch_url(url, timeout=15, ttl=120)
    data = json.loads(raw.decode("utf-8"))
    time_series = data.get("value", {}).get("timeSeries", [])

    sites: dict[str, dict] = {}
    for ts in time_series:
        src = ts.get("sourceInfo", {})
        code = src.get("siteCode", [{}])[0].get("value")
        if not code:
            continue
        loc = src.get("geoLocation", {}).get("geogLocation", {})
        var = ts.get("variable", {})
        var_code = var.get("variableCode", [{}])[0].get("value")
        values = ts.get("values", [{}])[0].get("value", [])
        latest = values[-1] if values else {}
        val = None
        try:
            val = float(latest.get("value"))
            if val <= -99999:
                val = None
        except (TypeError, ValueError):
            val = None

        entry = sites.setdefault(
            code,
            {
                "gageId": f"USGS-{code}",
                "usgsId": code,
                "name": src.get("siteName", f"USGS {code}").title(),
                "latitude": loc.get("latitude"),
                "longitude": loc.get("longitude"),
                "watershed": "Santa Cruz County (USGS)",
                "region": "santacruz",
                "stage": None,
                "flow": None,
                "timestamp": latest.get("dateTime"),
                "status": "Active",
                "gageType": "StreamStageDischarge",
            },
        )
        if var_code == "00065" and val is not None:
            entry["stage"] = val
            entry["timestamp"] = latest.get("dateTime") or entry["timestamp"]
        elif var_code == "00060" and val is not None:
            entry["flow"] = val
            entry["timestamp"] = latest.get("dateTime") or entry["timestamp"]

    return {"streams": list(sites.values()), "count": len(sites)}


SC_NWPS_LIDS = {
    "BTEC1": {"watershed": "San Lorenzo River", "corridorOrder": 1, "action": 14.0, "minor": 16.5, "moderate": 19.5, "major": 21.76},
    "SOQC1": {"watershed": "Soquel Creek", "corridorOrder": 2, "action": None, "minor": None, "moderate": None, "major": None},
    "XAPC1": {"watershed": "Aptos Creek", "corridorOrder": 3, "action": None, "minor": None, "moderate": None, "major": None},
    "CCFC1": {"watershed": "Corralitos / Pajaro", "corridorOrder": 4, "action": None, "minor": None, "moderate": None, "major": None},
    "PAJC1": {"watershed": "Pajaro River", "corridorOrder": 5, "action": None, "minor": None, "moderate": None, "major": None},
    "WSXC1": {"watershed": "Salsipuedes Creek", "corridorOrder": 6, "action": None, "minor": None, "moderate": None, "major": None},
    "WSVC1": {"watershed": "Watsonville Slough", "corridorOrder": 7, "action": None, "minor": None, "moderate": None, "major": None},
    "BFCC1": {"watershed": "Bodfish Creek", "corridorOrder": 8, "action": None, "minor": None, "moderate": None, "major": None},
}


def fetch_sc_gauges() -> dict:
    """Fetch Santa Cruz County stream gauges from NOAA NWPS (fast, with RFC flood thresholds)."""
    url = (
        f"{NWPS_API}/gauges?bbox.xmin=-122.35&bbox.ymin=36.85"
        "&bbox.xmax=-121.65&bbox.ymax=37.25&srid=EPSG_4326"
    )
    raw, _ = fetch_url(url, timeout=12, ttl=60)
    data = json.loads(raw.decode("utf-8"))
    gauges = []
    for g in data.get("gauges", []):
        lid = g.get("lid")
        if lid not in SC_NWPS_LIDS:
            continue
        meta = SC_NWPS_LIDS[lid]
        obs = g.get("status", {}).get("observed", {})
        fc = g.get("status", {}).get("forecast", {})
        stage = obs.get("primary")
        if stage is not None and stage <= -900:
            stage = None
        flow_kcfs = obs.get("secondary")
        flow = round(flow_kcfs * 1000, 1) if (flow_kcfs is not None and flow_kcfs > -900) else None
        fc_stage = fc.get("primary")
        if fc_stage is not None and fc_stage <= -900:
            fc_stage = None

        gauges.append({
            "gageId": lid,
            "usgsId": g.get("usgsId"),
            "name": g.get("name"),
            "latitude": g.get("latitude"),
            "longitude": g.get("longitude"),
            "watershed": meta["watershed"],
            "corridorOrder": meta["corridorOrder"],
            "stage": stage,
            "flow": flow,
            "forecastPeakStage": fc_stage,
            "forecastPeakTime": fc.get("validTime"),
            "timestamp": obs.get("validTime"),
            "floodCategory": obs.get("floodCategory"),
            "th1_direct": meta["action"],
            "th2_direct": meta["minor"],
            "th3_direct": meta["moderate"],
            "th4_direct": meta["major"],
            "hasForecast": lid == "BTEC1",
        })

    gauges.sort(key=lambda x: x["corridorOrder"])
    return {"streams": gauges, "count": len(gauges)}


SONOMA_NWPS_LIDS = {
    "GUEC1": {"watershed": "Russian River (Guerneville)", "corridorOrder": 1, "action": 29.0, "minor": 32.0, "moderate": 35.0, "major": 40.0},
    "RIOC1": {"watershed": "Russian River (Forestville / Hacienda)", "corridorOrder": 2, "action": 31.0, "minor": None, "moderate": None, "major": None},
    "MWEC1": {"watershed": "Mark West Creek (Forestville)", "corridorOrder": 3, "action": 50.5, "minor": 55.0, "moderate": 59.0, "major": 65.0},
    "AUSC1": {"watershed": "Austin Creek (Cazadero)", "corridorOrder": 4, "action": 18.5, "minor": 21.0, "moderate": 27.0, "major": 32.0},
    "HEAC1": {"watershed": "Russian River (Healdsburg)", "corridorOrder": 5, "action": 20.0, "minor": 23.0, "moderate": 27.0, "major": 29.0},
    "GEYC1": {"watershed": "Russian River (Geyserville)", "corridorOrder": 6, "action": 38.0, "minor": 39.7, "moderate": 46.0, "major": 50.0},
    "DRIC1": {"watershed": "Dry Creek (Healdsburg)", "corridorOrder": 7, "action": None, "minor": None, "moderate": None, "major": None},
    "RROC1": {"watershed": "Russian River (Hwy 1 / Jenner)", "corridorOrder": 8, "action": None, "minor": None, "moderate": None, "major": None},
    "SSAC1": {"watershed": "Santa Rosa Creek", "corridorOrder": 9, "action": None, "minor": None, "moderate": None, "major": None},
    "AGCC1": {"watershed": "Sonoma Creek (Agua Caliente)", "corridorOrder": 10, "action": None, "minor": None, "moderate": None, "major": None},
    "WDSC1": {"watershed": "Russian River (Windsor)", "corridorOrder": 11, "action": None, "minor": None, "moderate": None, "major": None},
    "LSEC1": {"watershed": "Laguna de Santa Rosa", "corridorOrder": 12, "action": None, "minor": None, "moderate": None, "major": None},
}


def fetch_sonoma_gauges() -> dict:
    """Fetch Sonoma County / Russian River gauges from NOAA NWPS with NWS flood thresholds."""
    url = (
        f"{NWPS_API}/gauges?bbox.xmin=-123.35&bbox.ymin=38.25"
        "&bbox.xmax=-122.45&bbox.ymax=38.85&srid=EPSG_4326"
    )
    raw, _ = fetch_url(url, timeout=12, ttl=60)
    data = json.loads(raw.decode("utf-8"))
    gauges = []
    for g in data.get("gauges", []):
        lid = g.get("lid")
        if lid not in SONOMA_NWPS_LIDS:
            continue
        meta = SONOMA_NWPS_LIDS[lid]
        obs = g.get("status", {}).get("observed", {})
        fc = g.get("status", {}).get("forecast", {})
        stage = obs.get("primary")
        if stage is not None and stage <= -900:
            stage = None
        flow_kcfs = obs.get("secondary")
        flow = round(flow_kcfs * 1000, 1) if (flow_kcfs is not None and flow_kcfs > -900) else None
        fc_stage = fc.get("primary")
        if fc_stage is not None and fc_stage <= -900:
            fc_stage = None

        gauges.append({
            "gageId": lid,
            "usgsId": g.get("usgsId"),
            "name": g.get("name"),
            "latitude": g.get("latitude"),
            "longitude": g.get("longitude"),
            "watershed": meta["watershed"],
            "corridorOrder": meta["corridorOrder"],
            "stage": stage,
            "flow": flow,
            "forecastPeakStage": fc_stage,
            "forecastPeakTime": fc.get("validTime"),
            "timestamp": obs.get("validTime"),
            "floodCategory": obs.get("floodCategory"),
            "th1_direct": meta["action"],
            "th2_direct": meta["minor"],
            "th3_direct": meta["moderate"],
            "th4_direct": meta["major"],
            "hasForecast": fc_stage is not None,
        })

    gauges.sort(key=lambda x: x["corridorOrder"])
    return {"streams": gauges, "count": len(gauges)}


def fetch_sc_history(lid: str) -> dict:
    """Fetch observed + forecast stageflow from NOAA NWPS for a Santa Cruz gauge."""
    url = f"{NWPS_API}/gauges/{urllib.parse.quote(lid)}/stageflow"
    raw, _ = fetch_url(url, timeout=12, ttl=60)
    d = json.loads(raw.decode("utf-8"))
    obs = []
    for pt in d.get("observed", {}).get("data", []):
        val = pt.get("primary")
        sec = pt.get("secondary")
        if val is None or val <= -900:
            continue
        obs.append({
            "timestamp": pt.get("validTime"),
            "value": val,
            "rating": round(sec * 1000, 1) if (sec is not None and sec > -900) else None,
        })
    fc = []
    for pt in d.get("forecast", {}).get("data", []):
        val = pt.get("primary")
        if val is None or val <= -900:
            continue
        fc.append({
            "timestamp": pt.get("validTime"),
            "value": val,
        })
    return {"gageId": lid, "observed": obs, "forecast": fc}


def fetch_sc_tides() -> dict:
    """Fetch Santa Cruz (NOAA 9413745) high/low tide predictions and 6-min tide curve."""
    today = dt.date.today()
    begin = today.strftime("%Y%m%d")
    end = (today + dt.timedelta(days=1)).strftime("%Y%m%d")

    hilo_url = (
        f"{COOPS_API}?begin_date={begin}&end_date={end}&station=9413745"
        "&product=predictions&datum=MLLW&time_zone=lst_ldt&units=english&interval=hilo&format=json"
    )
    curve_url = (
        f"{COOPS_API}?begin_date={begin}&end_date={end}&station=9413745"
        "&product=predictions&datum=MLLW&time_zone=lst_ldt&units=english&interval=6&format=json"
    )
    hilo_raw, _ = fetch_url(hilo_url, timeout=10, ttl=600)
    curve_raw, _ = fetch_url(curve_url, timeout=10, ttl=600)
    return {
        "stationId": "9413745",
        "stationName": "Santa Cruz, Monterey Bay, CA",
        "datum": "MLLW (ft)",
        "hilo": json.loads(hilo_raw.decode("utf-8")).get("predictions", []),
        "curve": json.loads(curve_raw.decode("utf-8")).get("predictions", []),
    }


def _parse_ndbc_latest(station_id: str) -> dict | None:
    """Parse latest non-missing observation from NOAA NDBC realtime2 text file."""
    try:
        raw, _ = fetch_url(f"{NDBC_BASE}/{station_id}.txt", timeout=8, ttl=300)
        lines = raw.decode("utf-8", errors="ignore").splitlines()
        if len(lines) < 3:
            return None
        headers = lines[0].lstrip("#").split()
        vals = lines[2].split()
        row = dict(zip(headers, vals))

        def num(k: str) -> float | None:
            v = row.get(k)
            if not v or v in ("MM", "999", "99.0", "999.0"):
                return None
            try:
                return float(v)
            except ValueError:
                return None

        wvht_m = num("WVHT")
        wspd_ms = num("WSPD")
        gst_ms = num("GST")
        wtmp_c = num("WTMP")
        atmp_c = num("ATMP")
        return {
            "stationId": station_id,
            "timestamp": f"{row.get('YY')}-{row.get('MM')}-{row.get('DD')} {row.get('hh')}:{row.get('mm')} UTC",
            "waveHeightFt": round(wvht_m * 3.28084, 1) if wvht_m is not None else None,
            "dominantPeriodSec": num("DPD"),
            "avgPeriodSec": num("APD"),
            "meanWaveDirDeg": num("MWD"),
            "windDirDeg": num("WDIR"),
            "windSpeedKts": round(wspd_ms * 1.94384, 1) if wspd_ms is not None else None,
            "windGustKts": round(gst_ms * 1.94384, 1) if gst_ms is not None else None,
            "waterTempF": round(wtmp_c * 9 / 5 + 32, 1) if wtmp_c is not None else None,
            "airTempF": round(atmp_c * 9 / 5 + 32, 1) if atmp_c is not None else None,
            "pressureHpa": num("PRES"),
        }
    except Exception:
        return None


def fetch_sc_surf() -> dict:
    """Fetch Monterey Bay / Santa Cruz buoy observations and Open-Meteo marine forecast."""
    buoy_46042 = _parse_ndbc_latest("46042")
    buoy_46236 = _parse_ndbc_latest("46236")
    marine_url = (
        f"{OPEN_METEO_MARINE}?latitude=36.95&longitude=-122.02"
        "&current=wave_height,wave_direction,wave_period,swell_wave_height,swell_wave_period,swell_wave_direction"
        "&hourly=wave_height,swell_wave_height,swell_wave_period"
        "&length_unit=imperial&timezone=America%2FLos_Angeles&forecast_days=2"
    )
    marine_raw, _ = fetch_url(marine_url, timeout=10, ttl=300)
    marine = json.loads(marine_raw.decode("utf-8"))
    return {
        "buoy46042": buoy_46042,
        "buoy46236": buoy_46236,
        "marine": marine,
    }


class DashboardHandler(http.server.BaseHTTPRequestHandler):
    """HTTP handler serving the dashboard HTML and Valley Water / USGS proxy endpoints."""

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        # Concise request logging
        print(f"[{dt.datetime.now().strftime('%H:%M:%S')}] {self.address_string()} - {format % args}")

    def _send_json(self, obj: object, status: int = 200) -> None:
        body = json.dumps(obj).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_bytes(self, payload: bytes, ctype: str, status: int = 200) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        try:
            if path in ("/", "/index.html", "/san_jose_stream_dashboard.html"):
                if not DASHBOARD_HTML.exists():
                    self._send_json({"error": "Dashboard HTML not found"}, status=404)
                    return
                self._send_bytes(DASHBOARD_HTML.read_bytes(), "text/html; charset=utf-8")
                return

            if path in ("/santa_cruz", "/santa_cruz.html", "/santa_cruz_stream_dashboard.html"):
                if not SANTA_CRUZ_HTML.exists():
                    self._send_json({"error": "Santa Cruz dashboard HTML not found"}, status=404)
                    return
                self._send_bytes(SANTA_CRUZ_HTML.read_bytes(), "text/html; charset=utf-8")
                return

            if path in ("/sonoma", "/sonoma.html", "/sonoma_stream_dashboard.html"):
                if not SONOMA_HTML.exists():
                    self._send_json({"error": "Sonoma dashboard HTML not found"}, status=404)
                    return
                self._send_bytes(SONOMA_HTML.read_bytes(), "text/html; charset=utf-8")
                return

            if path == "/api/sonoma/gauges":
                self._send_json(fetch_sonoma_gauges())
                return

            if path == "/api/sonoma/history":
                lid = qs.get("id", ["GUEC1"])[0]
                self._send_json(fetch_sc_history(lid))
                return

            if path == "/api/sc/gauges":
                self._send_json(fetch_sc_gauges())
                return

            if path == "/api/sc/history":
                lid = qs.get("id", ["BTEC1"])[0]
                self._send_json(fetch_sc_history(lid))
                return

            if path == "/api/sc/tides":
                self._send_json(fetch_sc_tides())
                return

            if path == "/api/sc/surf":
                self._send_json(fetch_sc_surf())
                return

            if path == "/api/sensors":
                payload, ctype = fetch_url(f"{VALLEY_WATER_API}/sensor/current", ttl=45)
                self._send_bytes(payload, ctype)
                return

            if path == "/api/cameras":
                payload, ctype = fetch_url(f"{VALLEY_WATER_API}/cameras/all", ttl=120)
                self._send_bytes(payload, ctype)
                return

            if path == "/api/history":
                gage_id = qs.get("id", ["5138"])[0]
                days = int(qs.get("days", ["2"])[0])
                today = dt.date.today()
                start_str = qs.get("start", [(today - dt.timedelta(days=days)).isoformat()])[0]
                end_str = qs.get("end", [today.isoformat()])[0]

                if gage_id.startswith("USGS-"):
                    site_no = gage_id.replace("USGS-", "")
                    url = (
                        f"{USGS_IV_API}?format=json&sites={urllib.parse.quote(site_no)}"
                        f"&parameterCd=00065,00060&startDT={start_str}&endDT={end_str}"
                    )
                    raw, _ = fetch_url(url, ttl=60)
                    usgs_data = json.loads(raw.decode("utf-8"))
                    # Normalize USGS format into Valley Water-like {data: [{timestamp, value, rating}]}
                    series_map: dict[str, dict] = {}
                    for ts in usgs_data.get("value", {}).get("timeSeries", []):
                        vcode = ts.get("variable", {}).get("variableCode", [{}])[0].get("value")
                        for pt in ts.get("values", [{}])[0].get("value", []):
                            t = pt.get("dateTime")
                            try:
                                val = float(pt.get("value"))
                                if val <= -99999:
                                    continue
                            except (TypeError, ValueError):
                                continue
                            rec = series_map.setdefault(t, {"id": gage_id, "timestamp": t, "value": None, "rating": None})
                            if vcode == "00065":
                                rec["value"] = val
                            elif vcode == "00060":
                                rec["rating"] = val
                    rows = sorted(series_map.values(), key=lambda x: x["timestamp"])
                    self._send_json({"metadata": {"id": gage_id}, "data": rows})
                    return

                url = (
                    f"{VALLEY_WATER_API}/sensorData/{urllib.parse.quote(gage_id)}"
                    f"/range/{urllib.parse.quote(start_str)}/{urllib.parse.quote(end_str)}"
                    "?includeRating=true&skipZeroValues=true"
                )
                payload, ctype = fetch_url(url, ttl=60)
                self._send_bytes(payload, ctype)
                return

            if path == "/api/forecast":
                gage_id = qs.get("id", ["5023_2"])[0]
                url = f"{VALLEY_WATER_API}/sensorData/forecast/{urllib.parse.quote(gage_id)}"
                payload, ctype = fetch_url(url, ttl=120)
                self._send_bytes(payload, ctype)
                return

            if path == "/api/webcam":
                cid = qs.get("cid", ["9029"])[0]
                info = parse_webcam_page(cid)
                self._send_json(info)
                return

            if path == "/api/webcam_img":
                img_path = qs.get("path", [""])[0]
                if not img_path.startswith("/images/temp/webcams/"):
                    self._send_json({"error": "Invalid webcam image path"}, status=400)
                    return
                payload, ctype = fetch_url(f"{VALLEY_WATER_WEBCAM_BASE}{img_path}", ttl=60)
                self._send_bytes(payload, ctype)
                return

            if path == "/api/santacruz":
                self._send_json(fetch_santa_cruz_usgs())
                return

            self._send_json({"error": f"Unknown endpoint: {path}"}, status=404)
        except urllib.error.HTTPError as exc:
            self._send_json({"error": f"Upstream HTTP {exc.code}: {exc.reason}"}, status=502)
        except Exception as exc:
            self._send_json({"error": str(exc)}, status=500)


class ReusableTCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True


def main() -> None:
    parser = argparse.ArgumentParser(description="San Jose Stream Gauge & Webcam Dashboard Server")
    parser.add_argument("--port", type=int, default=8765, help="Port to listen on (default: 8765)")
    parser.add_argument("--host", default="127.0.0.1", help="Host to bind to (default: 127.0.0.1)")
    args = parser.parse_args()

    with ReusableTCPServer((args.host, args.port), DashboardHandler) as httpd:
        print(f"San Jose Stream Gauge & Webcam Dashboard running at http://{args.host}:{args.port}/")
        print("Press Ctrl+C to stop.")
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\nShutting down server.")


if __name__ == "__main__":
    main()
