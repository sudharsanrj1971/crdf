/**
 * Single AGENTS constant array defining all 16 agents in the CRDF verification pipeline.
 */
export const AGENTS = [
  "Authentication & Session Guardian",
  "Claim Intake Specialist",
  "Claim Decomposer",
  "Document OCR Agent",
  "Image Authenticity Evaluator",
  "Video Analysis Agent",
  "Source Authentication Agent",
  "Evidence Collector",
  "Source Credibility Scorer",
  "Contradiction Detector",
  "Independent Cross-Verifier",
  "Risk & Severity Assessor",
  "Confidence Scorer",
  "Final Decision Maker",
  "Report Writer",
  "Quality Verifier",
] as const;

export type AgentName = typeof AGENTS[number];

export interface AgentStep {
  agent: string;
  durationMs: number;
  status: 'completed' | 'skipped' | 'flagged';
  detail?: string;
}
