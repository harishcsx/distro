export type SeverityLevel = "critical" | "urgent" | "routine";

export interface Region { x: number; y: number; w: number; h: number; peak_x: number; peak_y: number }

export interface Finding {
  label: string;
  display: string;
  probability: number;
  threshold: number;
  positive: boolean;
  uncertainty: number;
  needs_review: boolean;
  severity: SeverityLevel;
  zone: string | null;
  region: Region | null;
  caption: string | null;
  heatmap: string | null;
}

export interface AiResult {
  model_version: string;
  findings: Finding[];
  impression: string;
  urgency: number;
  needs_review: boolean;
  quality: { issues: string[]; ok: boolean };
  ood: { score: number | null; cutoff: number | null; flagged: boolean };
  heatmap_size: number;
  latency_ms: number;
  notice: string;
}

export interface StudySummary {
  id: string;
  accession: string;
  created_at: string;
  source: string;
  status: "unread" | "in_progress" | "signed";
  flagged: boolean;
  assigned_to: string;
  urgency: number;
  needs_review: boolean;
  top_finding: string;
  top_probability: number;
  ai_version: string;
  age: number | null;
  sex: string | null;
  view: string | null;
  quality_issues: string;
  ood: boolean;
  analysed: boolean;
}

export interface Correction { label: string; verdict: "agree" | "disagree" | "added"; note: string; doctor: string; region: unknown }

export interface StudyDetail extends StudySummary {
  ai: AiResult | null;
  corrections: Correction[];
  report: null | {
    doctor: string; ts: string; ai_version: string; final_findings: string[];
    changes: { added: string[]; removed: string[]; impression_edited: boolean }; impression: string;
  };
}

export const URGENCY: Record<number, SeverityLevel | "normal"> = { 3: "critical", 2: "urgent", 1: "routine", 0: "normal" };
