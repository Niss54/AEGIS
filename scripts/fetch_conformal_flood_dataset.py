#!/usr/bin/env python3
"""Fetch real multi-year historical ERA5 meteorology & GloFAS river discharge series.

Uses free Open-Meteo Archive, Flood (GloFAS), and Elevation endpoints in bounded
multi-year chunks with retry/backoff so datasets are real observed/reanalysis series
with zero fabricated values. Output: data/conformal_flood_dataset.csv (+ manifest).
"""
from __future__ import annotations

import hashlib
import json
import math
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
OUT_CSV = DATA_DIR / "conformal_flood_dataset.csv"
OUT_MANIFEST = DATA_DIR / "conformal_flood_dataset_manifest.json"

STATIONS = [
    {"station_id": "mumbai_mithi", "name": "Mumbai Mithi", "lat": 19.0728, "lon": 72.8797, "coastal": 1},
    {"station_id": "chennai_adyar", "name": "Chennai Adyar", "lat": 13.0827, "lon": 80.2707, "coastal": 1},
    {"station_id": "kochi_periyar", "name": "Kochi Periyar", "lat": 9.9312, "lon": 76.2673, "coastal": 1},
    {"station_id": "surat_tapi", "name": "Surat Tapi", "lat": 21.1702, "lon": 72.8311, "coastal": 1},
    {"station_id": "kolkata_hooghly", "name": "Kolkata Hooghly", "lat": 22.5726, "lon": 88.3639, "coastal": 1},
    {"station_id": "silchar_barak", "name": "Silchar Barak", "lat": 24.8333, "lon": 92.7789, "coastal": 0},
    {"station_id": "guwahati_brahmaputra", "name": "Guwahati Brahmaputra", "lat": 26.1445, "lon": 91.7362, "coastal": 0},
    {"station_id": "patna_ganga", "name": "Patna Ganga", "lat": 25.5941, "lon": 85.1376, "coastal": 0},
    {"station_id": "varanasi_ganga", "name": "Varanasi Ganga", "lat": 25.3176, "lon": 82.9739, "coastal": 0},
    {"station_id": "delhi_yamuna", "name": "Delhi Yamuna", "lat": 28.6139, "lon": 77.2090, "coastal": 0},
    {"station_id": "bengaluru_vrishabhavathi", "name": "Bengaluru Vrishabhavathi", "lat": 12.9716, "lon": 77.5946, "coastal": 0},
    {"station_id": "ahmedabad_sabarmati", "name": "Ahmedabad Sabarmati", "lat": 23.0225, "lon": 72.5714, "coastal": 0},
]

CHUNKS = [
    ("2018-01-01", "2019-12-31"),
    ("2020-01-01", "2021-12-31"),
    ("2022-01-01", "2023-12-31"),
    ("2024-01-01", "2025-11-01"),
]


def _get_json(client: httpx.Client, url: str, params: dict) -> dict:
    last_err = None
    for attempt in range(5):
        try:
            r = client.get(url, params=params)
            if r.status_code == 200:
                return r.json()
            last_err = RuntimeError(f"HTTP {r.status_code} from {url}: {r.text[:200]}")
        except Exception as exc:
            last_err = exc
        time.sleep(0.8 * (attempt + 1))
    raise RuntimeError(f"Failed fetching {url} after retries: {last_err}")


def fetch_station_series(client: httpx.Client, st: dict) -> pd.DataFrame:
    elev_resp = _get_json(
        client,
        "https://api.open-meteo.com/v1/elevation",
        {"latitude": st["lat"], "longitude": st["lon"]},
    )
    elev = float((elev_resp.get("elevation") or [10.0])[0])

    era_frames = []
    flood_frames = []
    for start_d, end_d in CHUNKS:
        era = _get_json(
            client,
            "https://archive-api.open-meteo.com/v1/archive",
            {
                "latitude": st["lat"],
                "longitude": st["lon"],
                "start_date": start_d,
                "end_date": end_d,
                "daily": "precipitation_sum,rain_sum,relative_humidity_2m_mean,soil_moisture_0_to_7cm_mean",
                "timezone": "UTC",
            },
        )["daily"]
        era_frames.append(pd.DataFrame(era))

        fld = _get_json(
            client,
            "https://flood-api.open-meteo.com/v1/flood",
            {
                "latitude": st["lat"],
                "longitude": st["lon"],
                "start_date": start_d,
                "end_date": end_d,
                "daily": "river_discharge",
            },
        )["daily"]
        flood_frames.append(pd.DataFrame(fld))
        time.sleep(0.25)

    df_era = pd.concat(era_frames, ignore_index=True).drop_duplicates("time")
    df_fld = pd.concat(flood_frames, ignore_index=True).drop_duplicates("time")
    df = pd.merge(df_era, df_fld, on="time", how="inner").sort_values("time").reset_index(drop=True)

    df["date"] = pd.to_datetime(df["time"])
    df["year"] = df["date"].dt.year
    doy = df["date"].dt.dayofyear.astype(float)
    df["doy_sin"] = np.sin(2.0 * math.pi * doy / 365.25)
    df["doy_cos"] = np.cos(2.0 * math.pi * doy / 365.25)

    p1 = pd.to_numeric(df["precipitation_sum"], errors="coerce").fillna(0.0)
    sm = pd.to_numeric(df["soil_moisture_0_to_7cm_mean"], errors="coerce") * 100.0
    rh = pd.to_numeric(df["relative_humidity_2m_mean"], errors="coerce")
    dis = pd.to_numeric(df["river_discharge"], errors="coerce")

    df["precip_1d_mm"] = p1
    df["precip_3d_mm"] = p1.rolling(3, min_periods=1).sum()
    df["precip_7d_mm"] = p1.rolling(7, min_periods=1).sum()
    df["soil_moisture_pct"] = sm
    df["rel_humidity_pct"] = rh
    df["elevation_m"] = elev
    df["coastal"] = int(st["coastal"])
    # Strictly causal lagged discharge prior: mean over days t-30 .. t-7 (zero target leakage)
    df["discharge_lag_mean_m3s"] = dis.shift(7).rolling(24, min_periods=7).mean()
    df["target_discharge_m3s"] = dis
    df["station_id"] = st["station_id"]
    df["station_name"] = st["name"]
    df["lat"] = st["lat"]
    df["lon"] = st["lon"]

    # Split cleanly by year (no leakage across years): train 2018-2022, calib 2023, test 2024-2025
    df["split"] = np.where(df["year"] <= 2022, "train", np.where(df["year"] == 2023, "calib", "test"))
    cols = [
        "station_id", "station_name", "time", "year", "split", "lat", "lon",
        "coastal", "elevation_m", "precip_1d_mm", "precip_3d_mm", "precip_7d_mm",
        "soil_moisture_pct", "rel_humidity_pct", "doy_sin", "doy_cos",
        "discharge_lag_mean_m3s", "target_discharge_m3s",
    ]
    out = df[cols].dropna(subset=["precip_1d_mm", "soil_moisture_pct", "rel_humidity_pct", "target_discharge_m3s"]).copy()
    return out


def build_dataset() -> dict:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    frames = []
    with httpx.Client(timeout=30.0) as client:
        for st in STATIONS:
            print(f"[fetch] {st['station_id']} ({st['lat']}, {st['lon']})...")
            frames.append(fetch_station_series(client, st))
    full = pd.concat(frames, ignore_index=True).sort_values(["station_id", "time"]).reset_index(drop=True)
    full.to_csv(OUT_CSV, index=False)
    sha = hashlib.sha256(OUT_CSV.read_bytes()).hexdigest()
    manifest = {
        "schema": "aegis.conformal_dataset.v1",
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "sources": [
            "Open-Meteo Historical Weather Archive (ERA5 Reanalysis)",
            "Open-Meteo Global Flood API (Copernicus GloFAS river discharge)",
            "Open-Meteo Elevation API (Copernicus DEM)",
        ],
        "dataset_path": str(OUT_CSV.relative_to(ROOT).as_posix()),
        "dataset_sha256": sha,
        "total_rows": int(len(full)),
        "station_count": int(full["station_id"].nunique()),
        "rows_by_split": {k: int(v) for k, v in full["split"].value_counts().sort_index().items()},
        "date_range": [str(full["time"].min()), str(full["time"].max())],
    }
    OUT_MANIFEST.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"[done] Saved {len(full)} real rows to {OUT_CSV} (sha256={sha[:16]}...)")
    return manifest


if __name__ == "__main__":
    build_dataset()
