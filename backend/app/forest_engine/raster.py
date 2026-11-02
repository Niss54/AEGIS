"""
Windowed reads of Sentinel-2 COGs: only the pixels around the project area
are downloaded, minimising bandwidth and latency.

Ported from ProofOfForest engine for AEGIS climate risk verification.
"""
from __future__ import annotations

import ctypes
import os
import time
from pathlib import Path

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.errors import RasterioIOError
from rasterio.windows import from_bounds

from .catalog import Scene

# GDAL performance tuning for COG access over HTTP
os.environ.setdefault("GDAL_DISABLE_READDIR_ON_OPEN", "EMPTY_DIR")
os.environ.setdefault("GDAL_HTTP_MAX_RETRY", "4")
os.environ.setdefault("GDAL_HTTP_RETRY_DELAY", "1")
os.environ.setdefault("GDAL_HTTP_TIMEOUT", "30")
os.environ.setdefault("GDAL_HTTP_CONNECTTIMEOUT", "15")
os.environ.setdefault("CPL_VSIL_CURL_ALLOWED_EXTENSIONS", ".tif")

# Sentinel-2 Scene Classification Layer classes accepted as a clear view of the ground.
# 4 vegetation, 5 not-vegetated (bare soil), 7 unclassified (low-probability cloud excluded).
# Rejected: 0 no data, 1 saturated, 2 dark/topographic shadow, 3 cloud shadow,
# 6 water, 8/9 cloud, 10 cirrus, 11 snow.
CLEAR_SCL = (4, 5, 7)


def _clear_vsi_curl_cache() -> None:
    """Best-effort clear of GDAL's in-memory /vsicurl/ cache after a truncated read."""
    try:
        pkg_parent = Path(rasterio.__file__).resolve().parent.parent
        for lib_dir in (pkg_parent / "rasterio.libs", Path(rasterio.__file__).resolve().parent / ".dylibs"):
            if not lib_dir.is_dir():
                continue
            for lib_path in sorted(lib_dir.glob("*gdal*")):
                try:
                    lib = ctypes.CDLL(str(lib_path))
                    fn = getattr(lib, "VSICurlClearCache", None)
                    if fn is not None:
                        fn()
                        return
                except OSError:
                    continue
    except Exception:
        pass


def read_band(scene: Scene, asset: str, bounds, shape, resampling=Resampling.bilinear) -> np.ndarray:
    """Read `asset` of `scene` over UTM `bounds` (left, bottom, right, top) resampled to `shape`."""
    href = scene.hrefs[asset]
    last_exc: Exception | None = None
    for attempt in range(4):
        try:
            env_kwargs = {"CPL_VSIL_CURL_NON_CACHED": f"/vsicurl/{href}"} if attempt > 0 else {}
            with rasterio.Env(**env_kwargs):
                with rasterio.open(href) as src:
                    win = from_bounds(*bounds, transform=src.transform)
                    return src.read(1, window=win, out_shape=shape, resampling=resampling, boundless=True, fill_value=0)
        except RasterioIOError as exc:
            last_exc = exc
            _clear_vsi_curl_cache()
            if attempt < 3:
                time.sleep(1.5 * (attempt + 1))
    raise last_exc  # type: ignore[misc]


def read_scene(scene: Scene, bounds, shape, rgb: bool = False) -> dict[str, np.ndarray]:
    """Surface reflectance for red/nir (+rgb) and a clear-sky mask on a common grid."""
    out: dict[str, np.ndarray] = {}
    raw_valid = np.ones(shape, bool)
    for asset in ("red", "nir") + (("green", "blue") if rgb else ()):
        dn = read_band(scene, asset, bounds, shape)
        raw_valid &= dn > 0
        scale, offset = scene.scale_offset[asset]
        out[asset] = dn.astype("f4") * scale + offset
    scl = read_band(scene, "scl", bounds, shape, resampling=Resampling.nearest)
    clear = np.isin(scl, CLEAR_SCL) & raw_valid & (out["red"] > 0) & (out["nir"] > 0)
    out["clear"] = clear
    out["scl"] = scl
    return out


def ndvi(red: np.ndarray, nir: np.ndarray) -> np.ndarray:
    """Compute NDVI = (NIR - Red) / (NIR + Red), clipped to [-1, 1]."""
    with np.errstate(divide="ignore", invalid="ignore"):
        v = (nir - red) / (nir + red)
    return np.clip(v, -1, 1)
