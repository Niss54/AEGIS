"""
Comprehensive scientific verification tests for AEGIS Satellite Verification Engine.
Ported from ProofOfForest's rigorous verification suite.

Tests on synthetic Sentinel-2 scenes (no network required):
- Real growth passes and earns verified credits
- Deforestation / clearing is strictly rejected
- Region-wide rain greening is rejected by Difference-in-Differences (despite naive pass)
- Cloud-covered evidence is rejected via Scene Classification Layer (SCL) mask
- Phenological season matching validation
- Canonical geometry hashing (WGS-84 coordinate rounding & keccak)
- Uncertainty deduction bounds (p50 - p10) / p50
- Cryptographic report reproducibility and tamper detection
- Dry-season persistence (filters ephemeral monsoon grass/crops from woody canopy)
- Spatial placebo tests (200 random landscape polygons) and boundary sensitivity (±20m jitter)
- Independent oracle reproduction verification
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from shapely.geometry import shape

import importlib
V = importlib.import_module("backend.app.forest_engine.verify")
from backend.app.forest_engine.catalog import Scene

GEOM = {
    "type": "Polygon",
    "coordinates": [[[77.0, 12.0], [77.01, 12.0], [77.01, 12.008], [77.0, 12.008], [77.0, 12.0]]]
}
EPSG = 32643
TEST_PARAMS = V.Params(pixel_m=30, placebo_count=20)

@pytest.fixture(autouse=True)
def bounded_science_grid(monkeypatch):
    # Smaller pixels/test count only for runtime; keep the production default 10m/200.
    import backend.app.forest_engine.__main__ as cli
    original = V.verify
    monkeypatch.setattr(V, "verify", lambda project, out_dir=None, p=TEST_PARAMS, **kw: original(project, out_dir, p, **kw))
    monkeypatch.setattr(cli, "verify", V.verify)
    monkeypatch.setattr(cli, "Params", lambda: TEST_PARAMS)



def project(**kw):
    p = {
        "id": "aegis-sat-test",
        "name": "AEGIS Satellite Verification Test",
        "geometry": GEOM,
        "baseline": {"year": 2019, "months": [3, 4]},
        "monitoring": {"year": 2025, "months": [3, 4]},
        "drySeason": {"year": 2026, "months": [3, 4]},
    }
    p.update(kw)
    return p


def fake_scene(year, i):
    return Scene(
        id=f"S2A_43PGQ_{year}030{i}_0_L2A",
        datetime=f"{year}-03-0{i}T05:00:00Z",
        tile=V.mgrs_tile(77.005, 12.004),
        cloud_cover=1.0,
        epsg=EPSG,
        hrefs={b: f"https://sentinel-cogs.s3.us-west-2.amazonaws.com/sentinel-s2-l2a-cogs/test/{b}.tif" for b in ("red","nir","green","blue","scl")},
        scale_offset={b: (1,0) for b in ("red","nir","green","blue","scl")}
    )


def install_synthetic_sentinel(monkeypatch, ndvi_fn, clear_fn=None):
    """ndvi_fn(year, inside_mask, rng) -> NDVI array; reflectances are synthesised from it."""
    _, _, _, shp, _, inside, ring = V._grid(shape(GEOM), EPSG, TEST_PARAMS)
    rng = np.random.default_rng(7)

    monkeypatch.setattr(V, "scenes", lambda tile, year, months, mc: [fake_scene(year, i) for i in range(1, 5)])

    def read_scene(scene, bounds, shape_, rgb=False):
        year = int(scene.id.split("_")[2][:4])
        v = np.clip(ndvi_fn(year, inside, rng) + rng.normal(0, 0.01, shape_), -0.9, 0.95)
        red = np.full(shape_, 0.08, "f4")
        nir = (red * (1 + v) / (1 - v)).astype("f4")
        clear = np.ones(shape_, bool) if clear_fn is None else clear_fn(year, inside, rng)
        out = {"red": red, "nir": nir, "clear": clear, "scl": np.full(shape_, 4)}
        if rgb:
            out["green"] = red.copy()
            out["blue"] = red.copy()
        return out

    monkeypatch.setattr(V, "read_scene", read_scene)
    return inside


def test_real_growth_passes_and_earns_credits(monkeypatch):
    install_synthetic_sentinel(monkeypatch, lambda y, inside, r: np.where(inside & (y >= 2025), 0.6, 0.15))
    rep = V.verify(project())
    assert rep["passed"] is True
    assert rep["results"]["netGain"] == pytest.approx(0.45, abs=0.02)
    assert rep["results"]["additionalCanopyHa"] > 50
    assert rep["results"]["creditTonnes"] > 0
    assert rep["attestation"]["netGain"] == round(rep["results"]["netGain"] * 10_000)


def test_clearing_is_rejected(monkeypatch):
    install_synthetic_sentinel(monkeypatch, lambda y, inside, r: np.where(inside & (y >= 2025), 0.1, 0.6))
    rep = V.verify(project())
    assert rep["passed"] is False
    assert rep["results"]["netGain"] < -0.4
    assert rep["results"]["creditTonnes"] == 0
    assert rep["attestation"]["creditTonnes"] == 0


def test_regional_rain_greening_is_rejected_although_naive_check_passes(monkeypatch):
    """Difference-in-differences removes regional rainfall shock that greens the entire landscape."""
    install_synthetic_sentinel(monkeypatch, lambda y, inside, r: np.full(inside.shape, 0.6 if y >= 2025 else 0.15))
    rep = V.verify(project())
    assert rep["results"]["naiveWouldPass"] is True
    assert abs(rep["results"]["netGain"]) < 0.02
    assert rep["passed"] is False


def test_cloud_covered_evidence_is_rejected(monkeypatch):
    def clear(y, inside, r):
        return r.random(inside.shape) > 0.97  # ~3% clear pixels per scene
    install_synthetic_sentinel(monkeypatch, lambda y, inside, r: np.where(inside & (y >= 2025), 0.6, 0.15), clear)
    rep = V.verify(project())
    cov = next(c for c in rep["checks"] if c["id"] == "coverage")
    assert cov["pass"] is False
    assert rep["passed"] is False


def test_seasons_must_match():
    with pytest.raises(ValueError, match="same calendar months"):
        V.verify(project(monitoring={"year": 2025, "months": [10, 11]}))


def test_geometry_hash_is_canonical():
    h = V.geometry_hash(GEOM)
    noisy = {"type": "Polygon", "coordinates": [[[x + 1e-9, y - 1e-9] for x, y in GEOM["coordinates"][0]]]}
    assert V.geometry_hash(noisy) == h
    moved = {"type": "Polygon", "coordinates": [[[x + 1e-4, y] for x, y in GEOM["coordinates"][0]]]}
    assert V.geometry_hash(moved) != h


def test_uncertainty_deduction_is_bounded(monkeypatch):
    install_synthetic_sentinel(monkeypatch, lambda y, inside, r: np.where(inside & (y >= 2025), 0.6, 0.15))
    rep = V.verify(project())
    d = rep["results"]["uncertaintyDeduction"]
    p = V.Params()
    assert p.min_uncertainty_deduction <= d <= p.max_uncertainty_deduction
    assert rep["results"]["creditTonnes"] <= rep["results"]["grossTonnes"] * (1 - p.min_uncertainty_deduction)


def test_report_hash_is_reproducible(monkeypatch, tmp_path):
    install_synthetic_sentinel(monkeypatch, lambda y, inside, r: np.where(inside & (y >= 2025), 0.6, 0.15))
    rep = V.verify(project())
    f = tmp_path / "report.json"
    f.write_text(json.dumps(rep, indent=2))
    ok = subprocess.run(
        [sys.executable, "-m", "backend.app.forest_engine", "check-hash", str(f)],
        capture_output=True, text=True, cwd=Path(__file__).resolve().parents[1]
    )
    assert ok.returncode == 0, ok.stdout + ok.stderr
    rep["results"]["creditTonnes"] += 1  # tamper
    f.write_text(json.dumps(rep, indent=2))
    bad = subprocess.run(
        [sys.executable, "-m", "backend.app.forest_engine", "check-hash", str(f)],
        capture_output=True, text=True, cwd=Path(__file__).resolve().parents[1]
    )
    assert bad.returncode == 1


def test_seasonal_grass_is_not_credited_as_forest(monkeypatch):
    """Green in monitoring window, brown in dry season -> rain-fed grass/crops, not trees."""
    install_synthetic_sentinel(monkeypatch, lambda y, inside, r: np.where(inside & (y == 2025), 0.6, 0.15))
    rep = V.verify(project(monitoring={"year": 2025, "months": [3, 4]}, drySeason={"year": 2026, "months": [3, 4]}))
    dry = next(c for c in rep["checks"] if c["id"] == "dryPersistence")
    assert dry["value"] < 0.05 and dry["pass"] is False
    assert rep["results"]["additionalCanopyHa"] == 0
    assert rep["passed"] is False


def test_placebo_and_boundary_checks(monkeypatch):
    install_synthetic_sentinel(monkeypatch, lambda y, inside, r: np.where(inside & (y >= 2025), 0.6, 0.15))
    rep = V.verify(project())
    v = rep["validation"]
    assert v["placeboCount"] == TEST_PARAMS.placebo_count
    assert v["placeboPValue"] == pytest.approx(1 / (1 + v["placeboCount"]), abs=1e-4)
    assert v["placeboFalsePositiveRate"] == 0
    assert set(v["boundaryNetGain"]) == {"erode20m", "dilate20m", "shiftN20m", "shiftS20m", "shiftE20m", "shiftW20m"}
    assert all(c["pass"] for c in rep["checks"] if c["id"] in ("placebo", "boundary"))


def test_oracle_reproduce_detects_any_edit(monkeypatch):
    from backend.app.forest_engine.__main__ import reproduce

    growth = lambda y, inside, r: np.where(inside & (y >= 2025), 0.6, 0.15)
    install_synthetic_sentinel(monkeypatch, growth)
    rep = json.loads(json.dumps(V.verify(project())))
    install_synthetic_sentinel(monkeypatch, growth)
    assert reproduce(rep) == []
    rep["results"]["netGain"] = 0.9
    rep["params"]["min_net_gain"] = 0.0
    assert reproduce(rep)[0].startswith("params")
    rep["params"]["min_net_gain"] = V.Params().min_net_gain
    assert reproduce(rep) == ["reportHash: content has changed"]


@pytest.mark.parametrize("dry", [None, {"year": 2025, "months": [3,4]}])
def test_direct_engine_requires_independent_dry_window(dry):
    value = project()
    if dry is None:
        del value["drySeason"]
    else:
        value["drySeason"] = dry
    with pytest.raises(ValueError):
        V.verify(value)


def test_no_clear_control_is_rejected_not_silently_approved(monkeypatch):
    install_synthetic_sentinel(monkeypatch, lambda y,i,r: np.where(i & (y >= 2025),0.6,0.15),
                               lambda y,i,r: i.copy())
    rep = V.verify(project())
    assert not rep["passed"]
    assert not next(c for c in rep["checks"] if c["id"] == "controlCoverage")["pass"]
    assert rep["results"]["controlDelta"] is None
    assert rep["attestation"]["controlDelta"] is None


def test_cloudy_independent_dry_season_rejects(monkeypatch):
    install_synthetic_sentinel(monkeypatch, lambda y,i,r: np.where(i & (y >= 2025),0.6,0.15),
                               lambda y,i,r: np.zeros(i.shape,bool) if y==2026 else np.ones(i.shape,bool))
    rep = V.verify(project())
    assert not rep["passed"]
    assert not next(c for c in rep["checks"] if c["id"] == "dryCoverage")["pass"]


def test_replay_never_rediscovers_scenes(monkeypatch):
    from backend.app.forest_engine.__main__ import reproduce
    growth = lambda y,i,r: np.where(i & (y >= 2025),0.6,0.15)
    install_synthetic_sentinel(monkeypatch,growth)
    report = V.verify(project())
    install_synthetic_sentinel(monkeypatch,growth)
    monkeypatch.setattr(V,"scenes",lambda *a: pytest.fail("Replay must use pinned scenes"))
    assert reproduce(report) == []


def test_untrusted_manifest_url_is_rejected():
    from dataclasses import asdict
    from backend.app.forest_engine.catalog import scene_from_manifest
    item = asdict(fake_scene(2025,1))
    item["hrefs"]["red"] = "http://127.0.0.1/private.tif"
    with pytest.raises(ValueError,match="Untrusted"):
        scene_from_manifest({"manifest":item})
