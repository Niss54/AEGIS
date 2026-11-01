"""Bounded, disk-backed jobs for observed vegetation evidence. No minting or settlement."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import math
import os
import re
import subprocess
import sys
import threading
import uuid
import calendar
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from shapely.geometry import shape
from backend.app.verification_contract import ClaimScope, envelope, VerificationLifecycle


class Window(BaseModel):
    model_config = ConfigDict(extra="forbid")
    year: int = Field(ge=2017, le=2100)
    months: list[int] = Field(min_length=1, max_length=3)

    @model_validator(mode="after")
    def valid_months(self):
        if any(m < 1 or m > 12 for m in self.months) or len(set(self.months)) != len(self.months):
            raise ValueError("Use 1-3 unique calendar months (1 through 12).")
        now = datetime.now(timezone.utc)
        if (self.year, max(self.months)) >= (now.year, now.month):
            raise ValueError("Observation windows must contain only completed months.")
        self.months = sorted(self.months)
        return self


class Polygon(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["Polygon"] = "Polygon"
    coordinates: list[list[tuple[float, float]]] = Field(min_length=1, max_length=10)

    @model_validator(mode="after")
    def valid_polygon(self):
        if sum(map(len, self.coordinates)) > 500:
            raise ValueError("Use at most 500 polygon vertices.")
        for ring in self.coordinates:
            if len(ring) < 4 or ring[0] != ring[-1]:
                raise ValueError("Each polygon ring must be closed and have at least 4 coordinates.")
            for lon, lat in ring:
                if not math.isfinite(lon) or not math.isfinite(lat) or not (-180 <= lon <= 180 and -60 <= lat <= 84):
                    raise ValueError("Coordinates must be finite [longitude, latitude], within -60 to 84 latitude.")
        g = shape(self.model_dump())
        if not g.is_valid or g.is_empty or g.area <= 0:
            raise ValueError("A nonempty, non-self-intersecting polygon is required.")
        x0, y0, x1, y1 = g.bounds
        if x1 - x0 > 0.25 or y1 - y0 > 0.25:
            raise ValueError("AOI extent must not exceed 0.25 degrees; antimeridian polygons are unsupported.")
        # Conservative preflight bound; the engine computes projected area and tile coverage.
        area_ha = g.area * 111320**2 * math.cos(math.radians(g.centroid.y)) / 10000
        if not 1 <= area_ha <= 1000:
            raise ValueError("AOI must be between 1 and 1000 hectares for this verification method.")
        return self


class ForestProject(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=80, pattern=r"^[a-zA-Z0-9_-]+$")
    name: str = Field(min_length=1, max_length=200)
    claim: str = Field(default="", max_length=2000)
    geometry: Polygon
    baseline: Window
    monitoring: Window
    drySeason: Window

    @model_validator(mode="after")
    def valid_windows(self):
        if self.baseline.months != self.monitoring.months:
            raise ValueError("Baseline and monitoring must use the same calendar months.")
        if self.baseline.year >= self.monitoring.year:
            raise ValueError("Monitoring must follow the baseline year.")
        if (self.drySeason.year, min(self.drySeason.months)) <= (self.monitoring.year, max(self.monitoring.months)):
            raise ValueError("Supply a separate later dry-season window; monitoring cannot verify its own persistence.")
        return self


def health() -> dict:
    needed = ("numpy", "rasterio", "pyproj", "shapely", "mgrs", "matplotlib", "eth_hash", "requests")
    missing = [name for name in needed if importlib.util.find_spec(name) is None]
    return {"available": not missing,
            "detail": "Satellite dependencies installed; source availability is checked during each job." if not missing
            else "Install requirements-forest.txt. Missing: " + ", ".join(missing)}


def check_report(report: dict) -> dict:
    from backend.app.forest_engine.verify import canonical_json, keccak_hex, to_attestation_fields
    body = {k: v for k, v in report.items() if k not in ("reportHash", "attestation")}
    try:
        # Never permit non-finite JSON in a submitted evidence document.
        json.dumps(body, allow_nan=False)
        hashed = keccak_hex(canonical_json(body)) == report.get("reportHash")
        derived = to_attestation_fields(report)
        attested = derived == report.get("attestation")
    except (ValueError, TypeError, KeyError, OverflowError):
        hashed, attested = False, False
    return {"hash_valid": hashed, "attestation_valid": attested,
            "scope": "Content integrity only; not source authenticity, scientific reproduction or certification."}


def _write(path: Path, value: dict):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _worker(kind: str, payload: dict, output_dir: Path) -> dict:
    source = output_dir / "input.json"
    _write(source, payload)
    with (output_dir / "worker.log").open("w", encoding="utf-8") as log:
        try:
            proc = subprocess.run(
                [sys.executable, "-m", "backend.app.forest_worker", kind, str(source), str(output_dir)],
                cwd=Path(__file__).resolve().parents[2], stdout=log, stderr=log,
                timeout=900, check=False,
                env={**os.environ, "MPLBACKEND": "Agg", "OMP_NUM_THREADS": "1"},
            )
        except subprocess.TimeoutExpired as exc:
            raise ValueError("Satellite processing exceeded the 15-minute limit. Narrow the observation windows.") from exc
    if proc.returncode:
        error = output_dir / "error.json"
        detail = json.loads(error.read_text(encoding="utf-8"))["error"] if error.exists() else "Satellite worker failed; inspect the server worker log."
        raise ValueError(detail)
    result = output_dir / ("report.json" if kind == "verify" else "result.json")
    return json.loads(result.read_text(encoding="utf-8"))


class ForestJobService:
    """Single API process, one active worker and at most four pending/running jobs.

    Reports survive restart. Pending work is marked interrupted, never reported as complete.
    Deploy one API worker; use an external queue before scaling to multiple processes.
    """
    def __init__(self, root: Path, runner=None):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.runner = runner or _worker
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="forest")
        self.lock = threading.RLock()
        self.pending = 0
        for meta in self.root.glob("*/job.json"):
            job = json.loads(meta.read_text(encoding="utf-8"))
            if job.get("status") in ("queued", "running"):
                job.update(status="failed", error="Processing interrupted by server restart. Submit again.")
                _write(meta, job)

    def _dir(self, job_id: str) -> Path:
        if not re.fullmatch(r"[a-f0-9]{32}", job_id):
            raise KeyError("Unknown forest job.")
        folder = self.root / job_id
        if not (folder / "job.json").is_file():
            raise KeyError("Unknown forest job.")
        return folder

    def submit(self, project: dict, kind="verify") -> dict:
        if kind not in ("verify", "reproduce"):
            raise ValueError("Unknown forest operation.")
        if kind == "verify":
            project = ForestProject.model_validate(project).model_dump(mode="json")
        if self.runner is _worker and not health()["available"]:
            raise RuntimeError(health()["detail"])
        with self.lock:
            if self.pending >= 4:
                raise RuntimeError("Forest processing queue is full. Retry after an active job completes.")
            if sum(1 for _ in self.root.glob("*/job.json")) >= 100:
                raise RuntimeError("Forest report storage limit reached. Archive old jobs before submitting more.")
            job = {"job_id": uuid.uuid4().hex, "kind": kind, "status": "queued",
                   "created_at": datetime.now(timezone.utc).isoformat(),
                   "data_mode": "observed_satellite", "settlement_eligible": False}
            if kind == 'reproduce':
                job['source_report_hash'] = project.get('reportHash')
            folder = self.root / job["job_id"]
            folder.mkdir()
            _write(folder / "job.json", job)
            self.pending += 1
            self.pool.submit(self._run, job.copy(), project, folder)
            return job

    def _run(self, job: dict, payload: dict, folder: Path):
        try:
            with self.lock:
                job["status"] = "running"
                _write(folder / "job.json", job)
            value = self.runner(job["kind"], payload, folder)
            if job["kind"] == "verify":
                # Preserve exact upstream report bytes/semantics; never fabricate a passed report.
                checks = check_report(value)
                if not checks["hash_valid"] or not checks["attestation_valid"]:
                    raise ValueError("Worker report failed integrity checks.")
                _write(folder / "report.json", value)
            else:
                _write(folder / "result.json", value)
            job["status"] = "completed"
        except Exception as exc:
            job.update(status="failed", error=str(exc) if isinstance(exc, ValueError) else "Satellite processing failed. Check the server logs and source availability.")
        finally:
            with self.lock:
                _write(folder / "job.json", job)
                self.pending -= 1

    def get(self, job_id: str) -> dict:
        with self.lock:
            folder = self._dir(job_id)
            job = json.loads((folder / "job.json").read_text(encoding="utf-8"))
        if job["status"] == "completed":
            if job["kind"] == "verify":
                job["report"] = self.report(job_id)
                report = job["report"]
                if "data" in report and "project" in report and "id" in report["project"]:
                    start, end = report["data"]["baseline"], report["data"]["drySeason"]
                    scope = ClaimScope(asset_id=report["project"]["id"], geometry_hash=report["project"]["geometryHash"],
                        period_start=f"{start['year']}-{min(start['months']):02d}-01",
                        period_end=f"{end['year']}-{max(end['months']):02d}-{calendar.monthrange(end['year'],max(end['months']))[1]}",
                        claim_type="vegetation_change", units="NDVI;hectares")
                    job["evidence"] = envelope(scope, {"inputs": report["data"], "report_hash": report["reportHash"],
                        "scientific_checks_passed": report["passed"], "independently_reproduced": False},
                        method=report["method"], data_mode="observed", lifecycle=VerificationLifecycle(
                            computation_completed=True, scientific_checks_passed=report['passed'], report_hash_matched=True))
            else:
                job["result"] = json.loads((folder / "result.json").read_text(encoding="utf-8"))
        return job

    def list_jobs(self) -> list[dict]:
        """Discover durable jobs without loading raster reports into every list response."""
        with self.lock:
            jobs = []
            for path in self.root.glob('*/job.json'):
                value = json.loads(path.read_text(encoding='utf-8'))
                jobs.append({k:value[k] for k in ('job_id','kind','status','created_at','error','source_report_hash') if k in value})
            return sorted(jobs, key=lambda value:value.get('created_at',''), reverse=True)

    def package(self, job_id: str) -> Path:
        """Export exact report bytes and verified images, without rewriting historical digests."""
        with self.lock:
            folder = self._dir(job_id)
            meta = json.loads((folder / 'job.json').read_text(encoding='utf-8'))
            if meta['kind'] != 'verify' or meta['status'] != 'completed':
                raise ValueError('Only completed analyses have portable evidence packages')
            report = self.report(job_id)
            images = [self.artifact(job_id, name) for name in report.get('evidence',{})]
            target = folder / 'evidence.zip'
            temporary = folder / 'evidence.zip.tmp'
            with zipfile.ZipFile(temporary, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
                archive.write(folder / 'report.json', 'report.json')
                for path in images:
                    archive.write(path, path.name)
                archive.write(Path(__file__).parent / 'forest_engine' / 'LICENSE', 'SOURCE_LICENSE.txt')
                archive.writestr('README.txt', 'AEGIS vegetation evidence, not certified offsets.\n'
                    'Verify integrity: python -m backend.app.forest_package evidence.zip\n'
                    'Reproduce scientific results using a new output directory:\n'
                    'python -m backend.app.forest_worker reproduce report.json fresh-replay\n'
                    'Integrity is not source authenticity or independent scientific reproduction.\n')
            temporary.replace(target)
            return target

    def report(self, job_id: str) -> dict:
        folder = self._dir(job_id)
        path = folder / "report.json"
        if not path.is_file():
            raise ValueError("A completed vegetation report is not available for this job.")
        report = json.loads(path.read_text(encoding="utf-8"))
        checks = check_report(report)
        if not checks["hash_valid"] or not checks["attestation_valid"]:
            raise ValueError("Stored report integrity check failed.")
        return report

    def artifact(self, job_id: str, name: str) -> Path:
        report = self.report(job_id)
        if not re.fullmatch(r"[a-zA-Z0-9_-]+\.png", name) or name not in report.get("evidence", {}):
            raise KeyError("Unknown evidence image.")
        path = self._dir(job_id) / name
        if not path.is_file():
            raise KeyError("Evidence image is unavailable.")
        if hashlib.sha256(path.read_bytes()).hexdigest() != report["evidence"][name]["sha256"]:
            raise ValueError("Evidence image integrity check failed.")
        return path

    def reproduce(self, job_id: str) -> dict:
        report = self.report(job_id)
        for name in report.get("evidence", {}):
            self.artifact(job_id, name)
        return self.submit(report, kind="reproduce")

    def close(self):
        self.pool.shutdown(wait=True)
