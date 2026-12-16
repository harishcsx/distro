export interface NodeRow {
  id: string; kind: string; display_name: string; active: boolean; quarantined: boolean; quarantine_reason: string;
  online: boolean; last_heartbeat: string | null; eps_spent: number; eps_budget: number;
  status: { dataset_count?: number; approved?: boolean; version?: string; inference_count?: number; cpu_percent?: number; gpu?: string;
    drift_input_psi?: number; drift_embedding_psi?: number; drift_prediction_shift?: number; agreement_rate?: number };
}
export interface Version {
  id: string; created_at: string; session_id: number | null; round: number; strategy: string; sha256: string; parent: string;
  participants: string[]; excluded: string[]; eps: Record<string, number>; status: string; notes: string;
  calibration: { temperature?: number; thresholds?: number[]; source?: string };
  metrics: {
    mean_auroc?: number | null; research_val_auroc?: number | null; loss?: number;
    per_class_auroc?: Record<string, number | null>;
    per_site?: Record<string, { mean_auroc: number | null; ece: number | null; n: number; per_class?: Record<string, number | null> }>;
    global_test?: { mean_auroc: number | null; n: number; per_class_auroc?: Record<string, number | null>; ece?: number; fairness?: Record<string, { n: number; mean_auroc: number | null; ece: number }> };
    external_validation?: { source: string; mean_auroc: number | null; n: number; per_class_auroc?: Record<string, number | null> };
    xai_sanity?: Record<string, unknown>;
  };
}
export interface RoundRow {
  session_id: number; round: number; node_id: string; num_examples: number; used: boolean; flagged: boolean;
  anomaly: { update_norm?: number; norm_z?: number; cosine_to_median?: number; distance_z?: number; anomaly_score?: number; reasons?: string[] };
  metrics: Record<string, number | string>;
  eval: Record<string, number | string>;
}
export interface Session {
  id: number; created_at: string; finished_at: string | null; status: string; config: Record<string, unknown>;
  started_by: string; base_version: string; current_round: number; error: string;
}
