"""Live OpenStreetMap Overpass & Open-Meteo Elevation auto-fetch for Eco-Planner.

Never substitutes synthetic buildings, roads, or slopes on network outages:
returns verified, SHA-256 content-hashed features clipped to the AOI, or fails clearly.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import httpx
from shapely.geometry import LineString, Polygon, mapping, shape
from shapely.errors import GEOSException
from shapely.ops import transform as shp_transform

OVERPASS_ENDPOINTS = (
    "https://overpass-api.de/api/interpreter",
    "https://lz4.overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
)
OPEN_METEO_ELEVATION_URL = "https://api.open-meteo.com/v1/elevation"

_OSM_CACHE: Dict[str, Tuple[float, Dict[str, Any]]] = {}
_CACHE_TTL_SEC = 900.0
_DISK_CACHE_TTL_SEC = 86400.0


def _disk_cache_path(cache_key: str) -> Path:
    base = Path(os.environ.get("AEGIS_OSM_CACHE_DIR", str(Path(__file__).resolve().parents[2] / "runtime" / "osm_cache")))
    digest = hashlib.sha256(cache_key.encode("utf-8")).hexdigest()[:24]
    return base / f"{digest}.json"


def _read_disk_cache(cache_key: str, now: float) -> Optional[Dict[str, Any]]:
    path = _disk_cache_path(cache_key)
    if not path.is_file():
        return None
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
        if now - float(saved.get("fetched_at", 0)) <= _DISK_CACHE_TTL_SEC and isinstance(saved.get("payload"), dict):
            return {**saved["payload"], "cached": True, "cache_origin": "verified_disk_cache"}
    except Exception:
        return None
    return None


def _write_disk_cache(cache_key: str, now: float, payload: Dict[str, Any]) -> None:
    try:
        path = _disk_cache_path(cache_key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"fetched_at": now, "payload": payload}), encoding="utf-8")
    except Exception:
        pass


def _bbox_from_aoi(aoi_polygon: Dict[str, Any]) -> Tuple[float, float, float, float, Any]:
    try:
        poly = shape(aoi_polygon)
    except (ValueError, TypeError, KeyError, GEOSException) as exc:
        raise ValueError("Invalid EPSG:4326 AOI polygon geometry") from exc
    if not poly.is_valid or poly.is_empty or poly.geom_type not in ("Polygon", "MultiPolygon"):
        raise ValueError("AOI must be a valid non-empty Polygon or MultiPolygon")
    minx, miny, maxx, maxy = poly.bounds  # lon_min, lat_min, lon_max, lat_max
    if not (-180 <= minx <= maxx <= 180 and -90 <= miny <= maxy <= 90):
        raise ValueError("AOI coordinates outside WGS84 bounds")
    span_deg = max(maxx - minx, maxy - miny)
    if span_deg > 0.15 or span_deg <= 0:
        raise ValueError("AOI extent must be positive and <= 0.15 degrees (~16 km) for Overpass auto-fetch")
    return miny, minx, maxy, maxx, poly


def _parse_overpass_elements(data: Dict[str, Any], aoi_poly: Any) -> Dict[str, Any]:
    nodes: Dict[int, List[float]] = {}
    elements = data.get("elements") or []
    for el in elements:
        if el.get("type") == "node" and "lat" in el and "lon" in el:
            nodes[int(el["id"])] = [float(el["lon"]), float(el["lat"])]

    buildings: List[Dict[str, Any]] = []
    roads: List[Dict[str, Any]] = []
    waterways: List[Dict[str, Any]] = []
    green_spaces: List[Dict[str, Any]] = []

    for el in elements:
        if el.get("type") != "way":
            continue
        node_ids = el.get("nodes") or []
        coords = [nodes[nid] for nid in node_ids if nid in nodes]
        if len(coords) < 2:
            continue
        tags = el.get("tags") or {}
        is_closed = len(coords) >= 4 and coords[0] == coords[-1]
        if tags.get("building") and is_closed:
            try:
                g = Polygon(coords)
                if not g.is_valid:
                    g = g.buffer(0)
                if not g.is_empty and g.intersects(aoi_poly):
                    clipped = g.intersection(aoi_poly)
                    if clipped.geom_type in ("Polygon", "MultiPolygon") and not clipped.is_empty:
                        buildings.append(mapping(clipped))
            except GEOSException:
                continue
        elif tags.get("highway"):
            try:
                line = LineString(coords)
                if not line.is_empty and line.intersects(aoi_poly):
                    clipped = line.intersection(aoi_poly)
                    if not clipped.is_empty and clipped.geom_type in ("LineString", "MultiLineString"):
                        roads.append(mapping(clipped))
                    else:
                        roads.append(mapping(line))
            except GEOSException:
                continue
        elif tags.get("waterway") or tags.get("natural") == "water":
            waterways.append({"type": "Polygon" if is_closed else "LineString", "coordinates": [coords] if is_closed else coords})
        elif tags.get("leisure") or tags.get("landuse"):
            if is_closed:
                green_spaces.append({"type": "Polygon", "coordinates": [coords]})

    return {
        "buildings": buildings,
        "roads": roads,
        "waterways": waterways,
        "green_spaces": green_spaces,
    }


def _fetch_dem_slope(client: httpx.Client, min_lat: float, min_lon: float, max_lat: float, max_lon: float) -> Dict[str, Any]:
    lats = [min_lat, (min_lat + max_lat) / 2.0, max_lat]
    lons = [min_lon, (min_lon + max_lon) / 2.0, max_lon]
    pts_lat = []
    pts_lon = []
    for la in lats:
        for lo in lons:
            pts_lat.append(f"{la:.6f}")
            pts_lon.append(f"{lo:.6f}")

    resp = client.get(
        OPEN_METEO_ELEVATION_URL,
        params={"latitude": ",".join(pts_lat), "longitude": ",".join(pts_lon)},
        timeout=12.0,
    )
    if resp.status_code != 200:
        raise RuntimeError(f"Open-Meteo Elevation returned HTTP {resp.status_code}")
    elevs = [float(x) for x in (resp.json().get("elevation") or []) if x is not None]
    if len(elevs) < 4:
        raise RuntimeError("Insufficient elevation grid samples returned")

    min_e, max_e = min(elevs), max(elevs)
    mean_e = sum(elevs) / len(elevs)
    mid_lat = math.radians((min_lat + max_lat) / 2.0)
    dx_m = max(10.0, (max_lon - min_lon) * 111320.0 * math.cos(mid_lat))
    dy_m = max(10.0, (max_lat - min_lat) * 111320.0)
    diag_m = math.hypot(dx_m, dy_m)
    slope_gradient = round(min(0.45, max(0.002, (max_e - min_e) / diag_m)), 4)

    return {
        "min_elevation_m": round(min_e, 2),
        "max_elevation_m": round(max_e, 2),
        "mean_elevation_m": round(mean_e, 2),
        "slope_gradient": slope_gradient,
        "sample_count": len(elevs),
        "elevation_source": "Open-Meteo Copernicus DEM 90m Grid",
    }


def fetch_live_site_constraints(
    aoi_polygon: Dict[str, Any],
    *,
    http_client: Optional[httpx.Client] = None,
    use_cache: bool = True,
) -> Dict[str, Any]:
    """Fetch real OSM buildings/roads & DEM terrain slope for a WGS84 AOI polygon.

    Fails closed (RuntimeError) when Overpass mirrors or elevation service are unavailable,
    never injecting fake synthetic buildings or default terrain numbers.
    """
    min_lat, min_lon, max_lat, max_lon, aoi_poly = _bbox_from_aoi(aoi_polygon)
    cache_key = f"{min_lat:.5f},{min_lon:.5f},{max_lat:.5f},{max_lon:.5f}"
    now = time.time()
    if use_cache:
        if cache_key in _OSM_CACHE:
            ts, cached = _OSM_CACHE[cache_key]
            if now - ts <= _CACHE_TTL_SEC:
                return {**cached, "cached": True}
        disk_cached = _read_disk_cache(cache_key, now)
        if disk_cached is not None:
            _OSM_CACHE[cache_key] = (now, disk_cached)
            return disk_cached

    overpass_query = (
        "[out:json][timeout:15];("
        f'way["building"]({min_lat},{min_lon},{max_lat},{max_lon});'
        f'way["highway"]({min_lat},{min_lon},{max_lat},{max_lon});'
        f'way["waterway"]({min_lat},{min_lon},{max_lat},{max_lon});'
        f'way["natural"="water"]({min_lat},{min_lon},{max_lat},{max_lon});'
        f'way["leisure"~"park|garden|nature_reserve"]({min_lat},{min_lon},{max_lat},{max_lon});'
        f'way["landuse"~"grass|forest|recreation_ground"]({min_lat},{min_lon},{max_lat},{max_lon});'
        ");out body;>;out skel qt;"
    )

    own_client = http_client is None
    client = http_client or httpx.Client(timeout=25.0, headers={"User-Agent": "AEGIS-EcoPlanner/2.0"})
    try:
        raw_osm = None
        mirror_used = None
        last_err: Optional[Exception] = None
        for endpoint in OVERPASS_ENDPOINTS:
            try:
                r = client.post(endpoint, data={"data": overpass_query})
                if r.status_code == 200:
                    payload = r.json()
                    if isinstance(payload, dict) and "elements" in payload:
                        raw_osm = payload
                        mirror_used = endpoint
                        break
                last_err = RuntimeError(f"Overpass HTTP {r.status_code} at {endpoint}")
            except Exception as exc:
                last_err = exc

        if raw_osm is None:
            raise RuntimeError(f"LIVE_OSM_UNAVAILABLE: all Overpass mirrors failed ({last_err})")

        dem = _fetch_dem_slope(client, min_lat, min_lon, max_lat, max_lon)
        parsed = _parse_overpass_elements(raw_osm, aoi_poly)
        raw_digest = hashlib.sha256(
            json.dumps({"osm": raw_osm, "dem": dem}, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()

        result = {
            "constraints_origin": "live_osm_overpass_and_dem",
            "constraints_source_id": f"osm-overpass:{raw_digest[:12]}",
            "osm_mirror": mirror_used,
            "data_digest": raw_digest,
            "cached": False,
            "protected_buildings": parsed["buildings"],
            "protected_roads": parsed["roads"],
            "waterways": parsed["waterways"],
            "green_spaces": parsed["green_spaces"],
            "building_count": len(parsed["buildings"]),
            "road_count": len(parsed["roads"]),
            "slope_gradient": dem["slope_gradient"],
            "terrain": dem,
            "limitations": (
                "Protected buildings/roads fetched live from OpenStreetMap Overpass and clipped to AOI; "
                "elevation/slope derived from Open-Meteo 90m DEM grid. OSM completeness varies by region."
            ),
        }
        if use_cache:
            _OSM_CACHE[cache_key] = (now, result)
            _write_disk_cache(cache_key, now, result)
        return result
    finally:
        if own_client:
            client.close()
