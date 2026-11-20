export interface ForestAudit {
  integrity_valid: boolean;
  report_pin_matched: boolean;
  report_sha256: string;
  images_checked: number;
  images_matched: number;
  issues: Array<{file: string; reason: string; expected_sha256?: string; actual_sha256?: string}>;
  scientific_replay_performed: false;
  settlement_verified: false;
  observation?: {
    project: string;
    source: string;
    method: string;
    windows: Array<{name: string; year: number; months: number[]; scene_ids: string[]}>;
    report_hash: string;
    project_delta_ndvi: number;
    control_delta_ndvi: number;
    net_gain_ndvi: number;
    reported_checks_passed: boolean;
    checks: Array<{id: string; label: string; value: number; threshold: number; pass: boolean}>;
    limitations: string[];
    evidence_refs: string[];
  };
  tamper_trial?: {detected: boolean; reason?: string; file?: string; expected_sha256?: string; actual_sha256?: string};
}
export function auditForestExample(tamperTrial?: boolean): ForestAudit;
export function auditForestDirectory(directory: string, expectedSha256: string): ForestAudit;

export interface PublicReviewerKey {
  public_key: string;
  reviewer_id: string;
  role: string;
  revoked?: boolean;
  not_before?: number;
  not_after?: number;
}
export type ReviewVerification =
  | {reviewer_signature_valid: false; decision: null; reason: string; settlement_verified: false}
  | {reviewer_signature_valid: true; decision: "APPROVED" | "REJECTED" | "CHANGES_REQUESTED"; reviewer_id: string; role: string; bundle_digest: string; settlement_verified: false};
export function verifyPortableReview(pkg: unknown, trust: Record<string, PublicReviewerKey>): ReviewVerification;

export interface PumpComparisonInput {
  demand_litres: number[];
  grid_intensity_gco2_kwh: number[];
  schedules: Array<{name: string; pumped_litres: number[]}>;
  policy?: Partial<Record<"initial_m3" | "reserve_m3" | "capacity_m3" | "pump_max_m3" | "energy_wh_per_m3", number>>;
}
export interface PumpComparison {
  data_mode: "supplied";
  method_version: "aegis-water-accounting-v1";
  scope: string;
  settlement_eligible: false;
  recommended: string[];
  schedules: Array<{
    name: string; eligible: boolean; baseline_co2_grams: string; operated_co2_grams: string;
    admissible_savings_grams: string | null; difference_score: string; water_debt_litres: string;
    minimum_storage_litres: string; final_storage_litres: string;
    first_violation: {hour: number; code: string; detail: string} | null; violation_codes: string[];
  }>;
}
export function compareWaterPlans(input: PumpComparisonInput, hubUrl: string): Promise<PumpComparison>;
