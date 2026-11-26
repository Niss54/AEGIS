"""Forest API boundary and job lifecycle tests; imagery is never fetched here.

The injected runner exercises the real persistence/HTTP layer. Its synthetic report
is explicitly a test fixture, not evidence of satellite accuracy.
"""
from __future__ import annotations

import copy
import json
import time
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app.forest import ForestJobService, ForestProject, check_report
from backend.app.routes.forest import get_service, router


@pytest.fixture
def project():
    return {
        "id": "forest-boundary-test",
        "name": "Synthetic integration test polygon",
        "claim": "Test input only",
        "geometry": {
            "type": "Polygon",
            "coordinates": [[[69.68, 23.24], [69.685, 23.24], [69.685, 23.245],
                             [69.68, 23.245], [69.68, 23.24]]],
        },
        "baseline": {"year": 2019, "months": [3, 4]},
        "monitoring": {"year": 2024, "months": [3, 4]},
        "drySeason": {"year": 2025, "months": [3, 4]},
    }


def test_valid_project_preserves_geometry_and_distinct_windows(project):
    validated = ForestProject.model_validate(project).model_dump(mode="json")
    assert validated["geometry"] == project["geometry"]
    assert validated["drySeason"] != validated["monitoring"]


@pytest.mark.parametrize("mutation", [
    lambda p: p.pop("drySeason"),
    lambda p: p.update(drySeason=copy.deepcopy(p["monitoring"])),
    lambda p: p.update(drySeason={"year": 2024, "months": [4, 5]}),
    lambda p: p.update(baseline=copy.deepcopy(p["monitoring"])),
    lambda p: p.update(baseline={"year": 2026, "months": [3, 4]}),
    lambda p: p.update(monitoring={"year": 2024, "months": [7, 8]}),
    lambda p: p.update(baseline={"year": 2019, "months": [0, 13]}),
    lambda p: p.update(baseline={"year": 2019, "months": [3, 3]}),
    lambda p: p.update(geometry={"type": "Point", "coordinates": [69.68, 23.24]}),
    lambda p: p.update(geometry={"type": "Polygon", "coordinates": []}),
    lambda p: p.update(geometry={"type": "Polygon", "coordinates": [
        [[69, 23], [70, 24], [70, 23], [69, 24], [69, 23]]]}),
    lambda p: p.update(geometry={"type": "Polygon", "coordinates": [
        [[69, 23], [71, 23], [71, 25], [69, 25], [69, 23]]]}),
    lambda p: p.update(geometry={"type": "Polygon", "coordinates": [
        [[179.99, 23], [-179.99, 23], [-179.99, 23.001], [179.99, 23.001], [179.99, 23]]]}),
])
def test_invalid_projects_cannot_start_analysis(project, mutation):
    mutation(project)
    with pytest.raises(ValueError):
        ForestProject.model_validate(project)


@pytest.fixture
def api(tmp_path, monkeypatch):
    # Job tests isolate transport/storage from scientific computation. Real
    # commitment validation is exercised separately below without this fixture.
    monkeypatch.setattr("backend.app.forest.check_report", lambda report: {
        "hash_valid": True, "attestation_valid": True,
    })
    services = []

    def make(runner):
        service = ForestJobService(tmp_path / str(len(services)), runner=runner)
        services.append(service)
        app = FastAPI()
        app.include_router(router, prefix="/api/v1")
        app.dependency_overrides[get_service] = lambda: service
        return TestClient(app), service

    yield make
    for service in services:
        service.close()


def finished(client, job_id):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        response = client.get(f"/api/v1/forest/jobs/{job_id}")
        assert response.status_code == 200, response.text
        job = response.json()
        if job["status"] in ("completed", "failed"):
            return job
        time.sleep(0.01)
    pytest.fail("Injected runner did not finish within five seconds")


def fixture_report(passed=False):
    return {
        "method": "synthetic-api-test-only",
        "passed": passed,
        "results": {"creditTonnes": 0, "netGain": 0.01},
        "checks": [{"id": "netGain", "value": 0.01, "threshold": 0.05, "pass": False}],
        "evidence": {},
    }


def test_rejected_science_completes_as_rejected_and_is_downloadable(api, project):
    calls = []
    report = fixture_report()

    def runner(kind, payload, output_dir):
        calls.append((kind, payload))
        return report

    client, _ = api(runner)
    response = client.post("/api/v1/forest/jobs", json=project)
    assert response.status_code == 202, response.text
    job_id = response.json()["job_id"]
    job = finished(client, job_id)
    assert job["status"] == "completed"
    assert job["report"]["passed"] is False
    assert job["report"]["checks"][0]["pass"] is False
    assert calls[0][0] == "verify"
    assert calls[0][1]["geometry"] == project["geometry"]
    download = client.get(f"/api/v1/forest/jobs/{job_id}/report")
    assert download.status_code == 200
    assert download.json() == report
    assert "attachment" in download.headers.get("content-disposition", "")


def test_runner_failure_never_generates_a_fallback_report(api, project):
    def runner(kind, payload, output_dir):
        raise RuntimeError("Archive unavailable")

    client, _ = api(runner)
    response = client.post("/api/v1/forest/jobs", json=project)
    assert response.status_code == 202
    job = finished(client, response.json()["job_id"])
    assert job["status"] == "failed"
    assert job.get("error")
    assert not job.get("report")
    assert client.get(f"/api/v1/forest/jobs/{job['job_id']}/report").status_code != 200


def test_reproduction_mismatch_is_preserved(api, project):
    def runner(kind, payload, output_dir):
        if kind == "reproduce":
            return {"reproduced": False, "differences": ["results.netGain differs"]}
        return fixture_report()

    client, _ = api(runner)
    first = client.post("/api/v1/forest/jobs", json=project).json()
    finished(client, first["job_id"])
    response = client.post(f"/api/v1/forest/jobs/{first['job_id']}/reproduce")
    assert response.status_code == 202, response.text
    replay = finished(client, response.json()["job_id"])
    assert replay["status"] == "completed"
    assert replay["result"]["reproduced"] is False
    assert replay["result"]["differences"] == ["results.netGain differs"]


def test_unknown_jobs_and_unlisted_artifacts_are_not_served(api, project):
    client, service = api(lambda kind, payload, out: fixture_report())
    assert client.get("/api/v1/forest/jobs/" + "0" * 32).status_code == 404
    initial = client.post("/api/v1/forest/jobs", json=project).json()
    finished(client, initial["job_id"])
    response = client.get(f"/api/v1/forest/jobs/{initial['job_id']}/evidence/private.txt")
    assert response.status_code in (404, 422)
    with pytest.raises((ValueError, KeyError)):
        service.artifact(initial["job_id"], "../project.json")


def test_invalid_request_returns_validation_error_before_runner(api, project):
    called = []
    client, _ = api(lambda *args: called.append(args))
    project["drySeason"] = project["monitoring"]
    response = client.post("/api/v1/forest/jobs", json=project)
    assert response.status_code == 422
    assert called == []


def committed_report():
    """Small independent fixture with every field needed by the attestation."""
    from backend.app.forest_engine.verify import canonical_json, keccak_hex, to_attestation_fields

    report = {
        "method": "synthetic-commitment-test-only",
        "project": {"geometryHash": "0x" + "12" * 32},
        "data": {"baseline": {"year": 2019}, "monitoring": {"year": 2024}},
        "results": {
            "projectNdviBaseline": 0.2, "projectNdviMonitoring": 0.4,
            "controlDelta": 0.1, "netGain": 0.1, "coverage": 0.9,
            "additionalCanopyHa": 2.5, "creditTonnes": 0,
        },
        "passed": False,
    }
    report["reportHash"] = keccak_hex(canonical_json(report))
    report["attestation"] = to_attestation_fields(report)
    return report


def test_report_integrity_rejects_changed_result_and_changed_attestation():
    report = committed_report()
    result = check_report(report)
    assert result["hash_valid"] is True
    assert result["attestation_valid"] is True
    edited = copy.deepcopy(report)
    edited["results"]["netGain"] = 0.9
    result = check_report(edited)
    assert result["hash_valid"] is False
    assert result["attestation_valid"] is False
    edited = copy.deepcopy(report)
    edited["attestation"]["creditTonnes"] = 5000
    result = check_report(edited)
    assert result["hash_valid"] is True
    assert result["attestation_valid"] is False


def test_hash_check_rejects_nonfinite_values():
    report = committed_report()
    report["results"]["netGain"] = float("nan")
    result = check_report(report)
    assert result["hash_valid"] is False
    assert result["attestation_valid"] is False


def test_real_commitment_verification_is_used_for_stored_reports(tmp_path, project):
    report = committed_report()
    service = ForestJobService(tmp_path, runner=lambda *args: report)
    try:
        job = service.submit(project)
        service.close()
        assert service.get(job["job_id"])["status"] == "completed"
        stored = tmp_path / job["job_id"] / "report.json"
        altered = json.loads(stored.read_text(encoding="utf-8"))
        altered["results"]["creditTonnes"] = 5000
        stored.write_text(json.dumps(altered), encoding="utf-8")
        with pytest.raises(ValueError, match="integrity"):
            service.report(job["job_id"])
    finally:
        service.close()
