"""
AEGIS Satellite Verification Engine
Ported from ProofOfForest's POF-NDVI-DiD v1.1 engine.

Provides real Sentinel-2 L2A satellite imagery analysis with:
- NDVI computation from NIR/Red bands
- Difference-in-Differences with control ring (300-1500m)
- 200 spatial placebo tests
- Dry-season persistence checks
- Boundary sensitivity analysis
- Canonical JSON reports with keccak hashes
- Independently reproducible verification reports
"""

from .verify import METHOD_ID, Params, geometry_hash, verify

__all__ = ["METHOD_ID", "Params", "geometry_hash", "verify"]
