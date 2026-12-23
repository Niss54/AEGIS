"""
AEGIS-CLIMATE: Panda Protocol Satellite Algorithmic Carbon MRV Engine
Phase 30.3: Remote Sensing Biomass Verification, Stoichiometric CO2 Sequestration & On-Chain Minting
Synthesized from karanjaxyz/panda (Sentinel-2 NDVI, Nature-Based Solutions, Polygon Token Proofs)
"""

import math
import time
import hashlib
import logging
from enum import Enum
from typing import Dict, List, Optional, Tuple, Any
from datetime import datetime, timezone
from pydantic import BaseModel, Field

logger = logging.getLogger("aegis.panda_carbon_mrv")

# Stoichiometric ratio: Molecular weight of CO2 (44) / Atomic weight of Carbon (12)
STOICHIOMETRIC_CO2_RATIO: float = 44.0 / 12.0  # ~3.6667


class BiomeType(str, Enum):
    MANGROVE_SPONGE = "MANGROVE_SPONGE"
    TROPICAL_MOIST_DECIDUOUS = "TROPICAL_MOIST_DECIDUOUS"
    URBAN_MIYAWAKI = "URBAN_MIYAWAKI"
    SEMI_ARID_SCRUB = "SEMI_ARID_SCRUB"


# Biome-specific carbon density parameter kappa (tons Carbon / hectare / delta_NDVI)
BIOME_KAPPA_FACTORS: Dict[BiomeType, float] = {
    BiomeType.MANGROVE_SPONGE: 14.2,
    BiomeType.TROPICAL_MOIST_DECIDUOUS: 11.5,
    BiomeType.URBAN_MIYAWAKI: 8.8,
    BiomeType.SEMI_ARID_SCRUB: 4.2
}


class MRVVerificationRequest(BaseModel):
    project_id: str = Field(default="prj_mumbai_mangrove", description="Registered MRV project ID")
    baseline_ndvi: Optional[float] = Field(default=None, ge=-1.0, le=1.0, description="Override baseline NDVI (t0)")
    current_ndvi: Optional[float] = Field(default=None, ge=-1.0, le=1.0, description="Override current Sentinel-2 NDVI (t1)")
    canopy_coverage_factor: Optional[float] = Field(default=None, ge=0.0, le=1.0, description="Canopy fraction [0.0, 1.0]")
    beneficiary_wallet: str = Field(
        default="0x71C8364860D4e0223E4c38AcEbA218175f78235C",
        description="Beneficiary EVM wallet for tokenized carbon certificates"
    )


class CarbonMRVProject(BaseModel):
    project_id: str
    project_name: str
    location_name: str
    state: str
    latitude: float
    longitude: float
    project_area_ha: float
    biome_type: BiomeType
    baseline_ndvi: float
    latest_ndvi: float
    canopy_coverage_factor: float
    total_credits_minted_tco2: float
    registration_date: str


class CarbonMRVVerificationResult(BaseModel):
    project_id: str
    project_name: str
    biome_type: BiomeType
    project_area_ha: float
    baseline_ndvi: float
    current_ndvi: float
    delta_ndvi: float
    biome_kappa: float
    canopy_coverage_factor: float
    delta_biomass_dry_tons: float
    sequestered_co2e_tons: float
    mintable_tokens: float
    beneficiary_wallet: str
    cryptographic_proof_hash: str
    local_digest_sha256: str = ""
    claim_key: str = ""
    verification_status: str = "local_estimate_only"
    polygon_amoy_tx_hash: Optional[str]
    ipfs_metadata_cid: Optional[str]
    data_mode: str = "synthetic"
    settlement_eligible: bool = False
    verification_tier: str
    governing_invariant: str
    verified_at: str


class PandaCarbonMRVEngine:
    """
    Satellite Algorithmic Carbon MRV Engine synthesizing karanjaxyz/panda.
    Converts Sentinel-2 multi-spectral NDVI temporal gains directly into stoichiometric
    dry biomass (tons C) and verifiable tCO2e nature-based carbon tokens.
    """

    def __init__(self):
        self._projects_catalog: Dict[str, CarbonMRVProject] = {
            "prj_mumbai_mangrove": CarbonMRVProject(
                project_id="prj_mumbai_mangrove",
                project_name="Mithi Estuary Mangrove Sponge Project",
                location_name="Mahim Creek & Mithi River Delta, Mumbai",
                state="Maharashtra",
                latitude=19.0435,
                longitude=72.8550,
                project_area_ha=120.0,
                biome_type=BiomeType.MANGROVE_SPONGE,
                baseline_ndvi=0.42,
                latest_ndvi=0.58,
                canopy_coverage_factor=0.85,
                total_credits_minted_tco2=0.0,
                registration_date="2024-01-15T00:00:00Z"
            ),
            "prj_sundarbans_delta": CarbonMRVProject(
                project_id="prj_sundarbans_delta",
                project_name="Sundarbans Biosphere Blue Carbon Reserve",
                location_name="Sundarbans National Park Coastal Belt",
                state="West Bengal",
                latitude=21.9497,
                longitude=88.9004,
                project_area_ha=1500.0,
                biome_type=BiomeType.MANGROVE_SPONGE,
                baseline_ndvi=0.55,
                latest_ndvi=0.69,
                canopy_coverage_factor=0.92,
                total_credits_minted_tco2=0.0,
                registration_date="2023-11-01T00:00:00Z"
            ),
            "prj_western_ghats": CarbonMRVProject(
                project_id="prj_western_ghats",
                project_name="Western Ghats Ecological Corridor Afforestation",
                location_name="Agumbe Rainforest Buffer Zone",
                state="Karnataka",
                latitude=13.5042,
                longitude=75.0935,
                project_area_ha=450.0,
                biome_type=BiomeType.TROPICAL_MOIST_DECIDUOUS,
                baseline_ndvi=0.48,
                latest_ndvi=0.64,
                canopy_coverage_factor=0.88,
                total_credits_minted_tco2=0.0,
                registration_date="2024-03-20T00:00:00Z"
            ),
            "prj_delhi_aravali": CarbonMRVProject(
                project_id="prj_delhi_aravali",
                project_name="Aravali Biodiversity Miyawaki Urban Sponge",
                location_name="South Delhi Ridge Protection Zone",
                state="Delhi NCR",
                latitude=28.5355,
                longitude=77.1557,
                project_area_ha=85.0,
                biome_type=BiomeType.URBAN_MIYAWAKI,
                baseline_ndvi=0.32,
                latest_ndvi=0.51,
                canopy_coverage_factor=0.78,
                total_credits_minted_tco2=0.0,
                registration_date="2024-05-10T00:00:00Z"
            ),
            "prj_bengaluru_lakes": CarbonMRVProject(
                project_id="prj_bengaluru_lakes",
                project_name="Vrishabhavathi Riparian Buffer Wetland",
                location_name="Bellandur-Varthur Wetland Restoration",
                state="Karnataka",
                latitude=12.9372,
                longitude=77.6744,
                project_area_ha=60.0,
                biome_type=BiomeType.URBAN_MIYAWAKI,
                baseline_ndvi=0.38,
                latest_ndvi=0.54,
                canopy_coverage_factor=0.80,
                total_credits_minted_tco2=0.0,
                registration_date="2024-06-01T00:00:00Z"
            )
        }

    def list_projects(self) -> List[CarbonMRVProject]:
        """Returns catalog of all registered satellite-monitored projects."""
        return list(self._projects_catalog.values())

    def get_project(self, project_id: str) -> Optional[CarbonMRVProject]:
        """Retrieves project profile by ID."""
        return self._projects_catalog.get(project_id)

    def calculate_biomass_and_co2(
        self,
        area_ha: float,
        delta_ndvi: float,
        biome_type: BiomeType,
        canopy_factor: float
    ) -> Tuple[float, float]:
        """
        Calculates:
        Delta_Biomass = A * max(0, Delta_NDVI) * kappa * f_canopy
        Delta_CO2e = Delta_Biomass * (44 / 12)
        """
        kappa = BIOME_KAPPA_FACTORS.get(biome_type, 10.0)
        clamped_delta_ndvi = max(0.0, delta_ndvi)
        clamped_canopy = max(0.0, min(1.0, canopy_factor))

        delta_biomass = area_ha * clamped_delta_ndvi * kappa * clamped_canopy
        sequestered_co2 = delta_biomass * STOICHIOMETRIC_CO2_RATIO

        return round(delta_biomass, 4), round(sequestered_co2, 4)

    def generate_cryptographic_proof(
        self,
        project_id: str,
        delta_ndvi: float,
        delta_biomass: float,
        sequestered_co2e: float,
        wallet: str,
        timestamp: str
    ) -> Tuple[str, Optional[str], Optional[str]]:
        """
        Returns a local SHA-256 simulation digest and absent transaction/storage receipts.
        """
        raw_proof = f"PANDA-MRV:{project_id}:{delta_ndvi:.4f}:{delta_biomass:.4f}:{sequestered_co2e:.4f}:{wallet}:{timestamp}"
        proof_hash = "0x" + hashlib.sha256(raw_proof.encode("utf-8")).hexdigest()

        return proof_hash, None, None

    def verify_carbon_mrv(self, req: MRVVerificationRequest) -> CarbonMRVVerificationResult:
        """
        Calculates an unverified biomass scenario. No observations are fetched,
        no tokens are minted, and no catalogue state is changed.
        """
        proj = self.get_project(req.project_id)
        if not proj:
            # Resilient fallback default for arbitrary / custom corridor
            proj = CarbonMRVProject(
                project_id=req.project_id,
                project_name=f"Custom Corridor ({req.project_id})",
                location_name="Planetary Ecological Reserve Corridor",
                state="Bharat Ecological Territory",
                latitude=20.5937,
                longitude=78.9629,
                project_area_ha=100.0,
                biome_type=BiomeType.MANGROVE_SPONGE,
                baseline_ndvi=0.40,
                latest_ndvi=0.55,
                canopy_coverage_factor=0.80,
                total_credits_minted_tco2=0.0,
                registration_date=datetime.now(timezone.utc).isoformat()
            )

        baseline_ndvi = req.baseline_ndvi if req.baseline_ndvi is not None else proj.baseline_ndvi
        current_ndvi = req.current_ndvi if req.current_ndvi is not None else proj.latest_ndvi
        canopy_factor = req.canopy_coverage_factor if req.canopy_coverage_factor is not None else proj.canopy_coverage_factor

        delta_ndvi = round(current_ndvi - baseline_ndvi, 4)
        kappa = BIOME_KAPPA_FACTORS.get(proj.biome_type, 10.0)

        delta_biomass, sequestered_co2e = self.calculate_biomass_and_co2(
            area_ha=proj.project_area_ha,
            delta_ndvi=delta_ndvi,
            biome_type=proj.biome_type,
            canopy_factor=canopy_factor
        )

        now_iso = datetime.now(timezone.utc).isoformat()
        proof_hash, tx_hash, ipfs_cid = self.generate_cryptographic_proof(
            project_id=proj.project_id,
            delta_ndvi=delta_ndvi,
            delta_biomass=delta_biomass,
            sequestered_co2e=sequestered_co2e,
            wallet=req.beneficiary_wallet,
            timestamp=now_iso
        )

        # Update running minted total
        # Simulation is read-only; it cannot update any issuance counter.


        raw_claim = f"{proj.project_id}|ndvi-{baseline_ndvi:.4f}-{current_ndvi:.4f}|{now_iso[:10]}|mrv-sim-v1"
        claim_key = hashlib.sha256(raw_claim.encode("utf-8")).hexdigest()

        return CarbonMRVVerificationResult(
            project_id=proj.project_id,
            project_name=proj.project_name,
            biome_type=proj.biome_type,
            project_area_ha=proj.project_area_ha,
            baseline_ndvi=baseline_ndvi,
            current_ndvi=current_ndvi,
            delta_ndvi=delta_ndvi,
            biome_kappa=kappa,
            canopy_coverage_factor=canopy_factor,
            delta_biomass_dry_tons=delta_biomass,
            sequestered_co2e_tons=sequestered_co2e,
            mintable_tokens=0.0,
            beneficiary_wallet=req.beneficiary_wallet,
            cryptographic_proof_hash=proof_hash,
            local_digest_sha256=proof_hash.removeprefix("0x"),
            claim_key=claim_key,
            verification_status="local_estimate_only",
            polygon_amoy_tx_hash=tx_hash,
            ipfs_metadata_cid=ipfs_cid,
            verification_tier="UNVERIFIED_SIMULATION",
            governing_invariant="Delta_Biomass = A * Delta_NDVI * kappa * f_canopy * (44 / 12)",
            verified_at=now_iso
        )


# Singleton instance
panda_mrv_engine = PandaCarbonMRVEngine()
