/**
 * CRDF Network & API Client
 * Centralizes backend communication with web_app.py and optional mock simulation.
 */
import { AGENTS, AgentStep } from './agents';
import type { AnalyzeResponse } from '../types';

export interface FileAttachments {
  image?: File;
  video?: File;
  document?: File;
}

export interface AnalysisResult {
  verdict: string;
  confidence: number;
  note?: string;
  steps: AgentStep[];
  evidence?: string[];
  /** Full markdown report produced by the pipeline (live mode only). */
  report?: string;
  /** Raw /analyze response, kept so the backend can render the PDF from it. */
  raw?: AnalyzeResponse;
}

/**
 * Backend base URL configuration.
 * Defaults to relative /api (or VITE_API_URL set at build time).
 */
export const API_BASE_URL = (
  import.meta.env.VITE_API_URL ||
  import.meta.env.VITE_BACKEND_URL ||
  '/api'
).replace(/\/+$/, '');
export const BACKEND_URL = API_BASE_URL;
export const BACKEND_LABEL = 'CRDF Backend';

const ACCESS_CODE_STORAGE_KEY = 'crdf_access_code';

export function getStoredAccessCode(): string {
  try {
    return sessionStorage.getItem(ACCESS_CODE_STORAGE_KEY) || '';
  } catch {
    return '';
  }
}

export function setStoredAccessCode(code: string): void {
  try {
    const trimmed = code.trim();
    if (trimmed) {
      sessionStorage.setItem(ACCESS_CODE_STORAGE_KEY, trimmed);
    } else {
      sessionStorage.removeItem(ACCESS_CODE_STORAGE_KEY);
    }
  } catch {}
}

function authHeaders(extra: Record<string, string> = {}): Record<string, string> {
  const code = getStoredAccessCode();
  return code ? { ...extra, 'X-Access-Code': code } : extra;
}

export async function checkAuthStatus(): Promise<{ accessCodeRequired: boolean }> {
  try {
    const res = await fetch(`${API_BASE_URL}/auth/status`, { method: 'GET' });
    if (!res.ok) return { accessCodeRequired: false };
    const body = await res.json().catch(() => ({}));
    return { accessCodeRequired: Boolean(body?.access_code_required) };
  } catch {
    return { accessCodeRequired: false };
  }
}

export async function verifyAccessCode(code: string): Promise<boolean> {
  const trimmed = code.trim();
  const res = await fetch(`${API_BASE_URL}/auth/verify`, {
    method: 'POST',
    headers: { 'X-Access-Code': trimmed },
  });
  if (res.ok) {
    setStoredAccessCode(trimmed);
    return true;
  }
  return false;
}

/**
 * Checks backend reachability via /api/health.
 * Will not throw or crash the UI upon network failure.
 */
export async function checkBackendHealth(): Promise<boolean> {
  try {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 10000);

    const res = await fetch(`${API_BASE_URL}/health`, {
      method: 'GET',
      signal: controller.signal,
    });
    clearTimeout(timeout);
    if (!res.ok) return false;
    // Backend reports ready:false when GEMINI_API_KEY is missing.
    const body = await res.json().catch(() => ({}));
    return body?.ready !== false;
  } catch {
    return false;
  }
}

/**
 * Analyzes a claim using either the live backend at VITE_BACKEND_URL or mock simulation.
 * 
 * - When isMock is false: Sends a multipart POST to {BACKEND_URL}/analyze.
 *   On failure, throws a detailed error containing the URL and status without silent fallback.
 * - When isMock is true: Simulates a local run with clear MOCK labeling.
 */
export async function analyzeClaim(
  claim: string,
  files: FileAttachments = {},
  isMock: boolean = false
): Promise<AnalysisResult> {
  const trimmedClaim = claim.trim();
  if (!trimmedClaim) {
    throw new Error('A claim statement is required to run verification.');
  }

  // --- MOCK MODE ---
  if (isMock) {
    await new Promise((resolve) => setTimeout(resolve, 1400));

    const lower = trimmedClaim.toLowerCase();
    const isFalse =
      lower.includes('flat earth') ||
      lower.includes('vaccines cause autism') ||
      lower.includes('moon landing was faked') ||
      lower.includes('5g causes covid') ||
      lower.includes('birds aren\'t real');

    const isQuestionable =
      lower.includes('alien') ||
      lower.includes('cryptocurrency') ||
      lower.includes('secret') ||
      lower.includes('conspiracy');

    let verdict = 'Verified True';
    let confidence = 94;

    if (isFalse) {
      verdict = 'Debunked / False';
      confidence = 98;
    } else if (isQuestionable) {
      verdict = 'Partially True';
      confidence = 68;
    } else if (trimmedClaim.length < 25) {
      verdict = 'Requires More Evidence';
      confidence = 54;
    }

    const steps: AgentStep[] = AGENTS.map((agentName, idx) => {
      const baseMs = 60 + ((idx * 27) % 110);
      let status: 'completed' | 'skipped' = 'completed';
      if (agentName.includes('Document') && !files.document) status = 'skipped';
      if (agentName.includes('Image') && !files.image) status = 'skipped';
      if (agentName.includes('Video') && !files.video) status = 'skipped';

      return {
        agent: agentName,
        durationMs: status === 'skipped' ? 12 : baseMs,
        status,
        detail: status === 'skipped' ? 'No input media attached' : `Completed evaluation in ${baseMs}ms`,
      };
    });

    return {
      verdict,
      confidence,
      note: 'Mock result. No backend was called.',
      steps,
      evidence: [
        'Cross-referencing with external knowledge graphs for factual consistency.',
        'Analyzing multimodal context: image metadata and scene recognition.',
        'Evaluating source provenance and historical reliability.',
        'Synthesizing agent consensus into final verdict.',
      ],
    };
  }

  // --- LIVE BACKEND MODE ---
  const targetUrl = `${API_BASE_URL}/analyze`;

  const getOrCreateSessionId = (): string => {
    try {
      const existing = localStorage.getItem('crdf_session_id');
      if (existing && existing.length >= 8) return existing;
      const rand = typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
        ? crypto.randomUUID().slice(0, 12)
        : Math.random().toString(36).substring(2, 14);
      const created = `crdf-${Date.now().toString(36)}-${rand}`;
      localStorage.setItem('crdf_session_id', created);
      return created;
    } catch {
      return `crdf-${Date.now().toString(36)}`;
    }
  };

  const formData = new FormData();
  formData.append('claim', trimmedClaim);
  formData.append('session_id', getOrCreateSessionId());
  if (files.image) formData.append('image', files.image);
  if (files.video) formData.append('video', files.video);
  if (files.document) formData.append('document', files.document);

  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), 11 * 60 * 1000);

  try {
    const response = await fetch(targetUrl, {
      method: 'POST',
      headers: authHeaders(),
      body: formData,
      signal: controller.signal,
    });

    if (!response.ok) {
      let errorMsg = `HTTP ${response.status} (${response.statusText || 'Error'})`;
      const bodyText = await response.text().catch(() => '');
      try {
        const json = JSON.parse(bodyText);
        const d = json.detail ?? json.message ?? json.error;
        if (d) errorMsg = typeof d === 'string' ? d : JSON.stringify(d);
      } catch {
        if (bodyText && bodyText.length < 200) errorMsg = bodyText;
      }
      throw new Error(errorMsg);
    }

    const data = (await response.json()) as AnalyzeResponse;

    // The pipeline reports its own failures in-band; never turn those into a verdict.
    if (data.text_pipeline_error) {
      throw new Error(`Pipeline error: ${data.text_pipeline_error}`);
    }
    if (!data.text_pipeline_report) {
      throw new Error('Backend returned no report.');
    }

    const { verdict, confidence } = extractVerdict(data);
    const steps = buildSteps(data, files);

    return {
      verdict,
      confidence,
      note: data.multimodal_summary_text || undefined,
      steps,
      report: data.text_pipeline_report,
      raw: data,
    };
  } catch (err: any) {
    console.error('CRDF live request failed:', err);
    const msg = err.name === 'AbortError' ? 'Request timed out' : (err.message || 'Connection failed');
    throw new Error(`${BACKEND_LABEL} (${targetUrl}): ${msg}`);
  } finally {
    clearTimeout(timeoutId);
  }
}

/**
 * Pull the final verdict + confidence out of the real pipeline output.
 * Order: the report's own verdict line -> structured final_verdicts -> "Undetermined"/0.
 * Nothing is defaulted to a favourable value.
 */
export function extractVerdict(data: AnalyzeResponse): { verdict: string; confidence: number } {
  const report = data.text_pipeline_report || '';
  const raw = (data.raw_pipeline_data || {}) as Record<string, any>;

  if (report.includes('CLAIM REQUIRES CLARIFICATION')) {
    return { verdict: 'Requires Clarification', confidence: 0 };
  }

  const fv: any[] = raw?.make_final_decision?.final_verdicts ?? [];
  if (fv.length) {
    const classes = Array.from(new Set(fv.map((v) => String(v.classification))));
    const scored = fv
      .filter((v) => String(v.classification) !== 'Unverifiable')
      .map((v) => Number(v.confidence_score))
      .filter((n) => !Number.isNaN(n));
    const allScores = fv.map((v) => Number(v.confidence_score)).filter((n) => !Number.isNaN(n));
    const pool = scored.length ? scored : allScores;
    const avg = pool.length ? Math.round(pool.reduce((a, b) => a + b, 0) / pool.length) : 0;
    const verdictLabel =
      classes.length === 1
        ? classes[0]
        : `Mixed (${classes.map((c) => `${fv.filter((v) => String(v.classification) === c).length} ${c}`).join(', ')})`;
    return { verdict: verdictLabel, confidence: avg };
  }

  const m = report.match(/final verdicts?[^:\n]*:\s*(.+?)\s*\|\s*confidence scores?[^:\n]*:\s*([\d.]+)/i);
  if (m) {
    return { verdict: m[1].replace(/\*+/g, '').trim(), confidence: Math.round(parseFloat(m[2])) };
  }

  return { verdict: 'Undetermined', confidence: 0 };
}

const AGENT_TO_TASK: Record<string, string> = {
  'Authentication & Session Guardian': 'validate_session',
  'Claim Intake Specialist': 'take_the_raw_user_task',
  'Claim Decomposer': 'decompose_claim_into_subclaims',
  'Document OCR Agent': 'extract_document_text',
  'Image Authenticity Evaluator': 'check_image_authenticity',
  'Video Analysis Agent': 'check_video_authenticity',
  'Source Authentication Agent': 'authenticate_cited_sources',
  'Evidence Collector': 'collect_evidence_for_subclaims',
  'Source Credibility Scorer': 'score_source_credibility',
  'Contradiction Detector': 'detect_contradictions',
  'Independent Cross-Verifier': 'cross_verify_independently',
  'Risk & Severity Assessor': 'assess_risk_and_severity',
  'Confidence Scorer': 'score_confidence',
  'Final Decision Maker': 'make_final_decision',
  'Report Writer': 'write_full_report',
  'Quality Verifier': 'verify_report_quality',
};

/** Agent steps reflect what actually ran with backend-measured task durations. */
function buildSteps(data: AnalyzeResponse, files: FileAttachments): AgentStep[] {
  const raw = (data.raw_pipeline_data || {}) as Record<string, unknown>;
  const durations = ((raw._task_durations_ms || {}) as Record<string, number>);
  const mm = data.multimodal_results;
  return AGENTS.map((agent) => {
    const taskKey = AGENT_TO_TASK[agent];
    const needsMedia =
      (agent.includes('Document') && !files.document && !mm?.document_analysis?.has_document) ||
      (agent.includes('Image') && !files.image && !mm?.image_analysis?.has_image) ||
      (agent.includes('Video') && !files.video && !mm?.video_analysis?.has_video);
    const hasRan =
      Boolean(taskKey && raw[taskKey] !== undefined) ||
      (agent.includes('Document') && Boolean(mm?.document_analysis?.has_document)) ||
      (agent.includes('Image') && Boolean(mm?.image_analysis?.has_image)) ||
      (agent.includes('Video') && Boolean(mm?.video_analysis?.has_video));
    const status: AgentStep['status'] = needsMedia ? 'skipped' : hasRan ? 'completed' : 'skipped';
    const durationMs = status === 'completed' && taskKey && typeof durations[taskKey] === 'number'
      ? Math.round(durations[taskKey])
      : 0;
    return {
      agent,
      durationMs,
      status,
      detail: needsMedia ? 'No input media attached' : status === 'skipped' ? 'Not run for this claim' : 'Completed',
    };
  });
}

/**
 * Asks the Python backend to render the PDF (CRDF sample-report layout) from the
 * exact /analyze response. Only available for live results.
 */
export async function generatePdf(claim: string, result: AnalysisResult): Promise<Blob> {
  if (!result.raw) {
    throw new Error('Backend PDF needs a live result. Mock results can use the local PDF export.');
  }
  const response = await fetch(`${API_BASE_URL}/generate_pdf`, {
    method: 'POST',
    headers: authHeaders({ 'Content-Type': 'application/json' }),
    body: JSON.stringify({ ...result.raw, claim }),
  });
  if (!response.ok) {
    let msg = `HTTP ${response.status}`;
    try {
      const j = await response.json();
      msg = typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail ?? j);
    } catch {}
    throw new Error(`PDF generation failed: ${msg}`);
  }
  return response.blob();
}
