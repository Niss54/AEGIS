"""Observed vegetation verification API, independent from legacy simulated carbon MRV."""
import os
from functools import lru_cache
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, JSONResponse

from backend.app.forest import ForestProject, ForestJobService, check_report, health
from pydantic import BaseModel, Field, ConfigDict
import json

router = APIRouter(prefix="/forest", tags=["Observed vegetation evidence"])


@lru_cache(maxsize=1)
def get_service():
    root = Path(os.environ.get("AEGIS_FOREST_STORAGE", Path(__file__).resolve().parents[3] / "runtime" / "forest"))
    return ForestJobService(root)


def call(fn, *args):
    try:
        return fn(*args)
    except KeyError as exc:
        raise HTTPException(404, str(exc).strip("'")) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except (RuntimeError, ImportError) as exc:
        raise HTTPException(503, "Forest dependencies or capacity unavailable. " + str(exc)) from exc


@router.get("/health")
def forest_health():
    return health()

@router.get('/jobs')
def list_jobs(service=Depends(get_service)):
    return call(service.list_jobs)

@router.get('/jobs/{job_id}/package')
def package(job_id: str, service=Depends(get_service)):
    return FileResponse(call(service.package, job_id), media_type='application/zip', filename='forest-evidence.zip')


@router.post("/jobs", status_code=202)
def submit(project: ForestProject, service=Depends(get_service)):
    return call(service.submit, project.model_dump(mode="json"))


@router.get("/jobs/{job_id}")
def status(job_id: str, service=Depends(get_service)):
    return call(service.get, job_id)


@router.get("/jobs/{job_id}/report")
def report(job_id: str, service=Depends(get_service)):
    value = call(service.report, job_id)
    return JSONResponse(value, headers={"Content-Disposition": 'attachment; filename="report.json"'})


@router.get("/jobs/{job_id}/evidence/{name}")
def evidence(job_id: str, name: str, service=Depends(get_service)):
    return FileResponse(call(service.artifact, job_id, name), media_type="image/png")


@router.post("/jobs/{job_id}/reproduce", status_code=202)
def reproduce(job_id: str, service=Depends(get_service)):
    return call(service.reproduce, job_id)


@router.post("/check-report")
def verify_hash(report: dict):
    return call(check_report, report)

class RawReport(BaseModel):
    model_config = ConfigDict(extra='forbid')
    report_text: str = Field(min_length=1,max_length=2_000_000)

@router.post('/check-report-text')
def verify_raw_report(req: RawReport):
    try:
        report = json.loads(req.report_text)
        if not isinstance(report,dict):
            raise ValueError('Report must be a JSON object')
        return check_report(report)
    except (ValueError,TypeError,KeyError) as exc:
        raise HTTPException(422,'Invalid report JSON: '+str(exc)) from exc
