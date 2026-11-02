"""
Subprocess worker for isolated execution of heavy satellite jobs (verify & reproduce).
Saves memory and avoids blocking the main FastAPI event loop or leaking GDAL state.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

from backend.app.forest_engine.verify import verify
from backend.app.forest_engine.__main__ import reproduce


def main():
    if len(sys.argv) < 4:
        sys.stderr.write("Usage: python -m backend.app.forest_worker <kind> <source_json> <output_dir>\n")
        sys.exit(2)

    kind = sys.argv[1]
    source_path = Path(sys.argv[2])
    output_dir = Path(sys.argv[3])
    output_dir.mkdir(parents=True, exist_ok=True)

    try:
        payload = json.loads(source_path.read_text(encoding="utf-8"))
        if kind == "verify":
            report = verify(payload, output_dir)
            report_file = output_dir / "report.json"
            report_file.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        elif kind == "reproduce":
            # Each replay re-fetches metadata and raster windows independently.
            from backend.app.forest_engine import catalog
            catalog.CACHE = Path(tempfile.mkdtemp(prefix='fresh-cache-', dir=output_dir))
            diffs = reproduce(payload)
            result = {
                "reproduced": len(diffs) == 0,
                "differences": diffs,
                "source_report_hash": payload.get("reportHash"), "fresh_cache": True,
                "cache_directory": catalog.CACHE.name
            }
            result_file = output_dir / "result.json"
            result_file.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        else:
            raise ValueError(f"Unknown job kind: {kind}")
        sys.exit(0)
    except Exception as exc:
        error_file = output_dir / "error.json"
        error_file.write_text(json.dumps({"error": str(exc)}, ensure_ascii=False, indent=2), encoding="utf-8")
        sys.stderr.write(f"Worker error: {exc}\n")
        sys.exit(1)


if __name__ == "__main__":
    main()
