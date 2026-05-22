// Shape matches backend Pydantic models in backend/app/api/schemas.py
// Update both files together when the contract changes.

export interface ChartSpec {
  type: "bar" | "line" | "pie";
  title: string;
  x_axis?: string | null;
  y_axis?: string | null;
  series: string[];
}

export interface RAGFinding {
  source: string;
  page?: number | string | null;
  snippet: string;
}

export interface QueryData {
  sql_results: Record<string, unknown>[];
  rag_findings: RAGFinding[];
}

export interface QueryMetadata {
  iterations: number;
  confidence_score: number;
  agents_used: string[];
  duration_ms: number;
  cache_hit?: boolean;
}

export interface QueryResponse {
  status: "success" | "error";
  session_id: string;
  summary: string;
  key_findings: string[];
  data: QueryData;
  charts: ChartSpec[];
  metadata: QueryMetadata | null;
  quality_warnings?: string[];
}

// SSE progress events
export type AgentStage =
  | "router"
  | "sql_agent"
  | "rag_agent"
  | "synthesizer"
  | "evaluator";

export interface ProgressEvent {
  stage: AgentStage;
  status: "started" | "finished";
  route?: string;
  rows?: number;
  chunks?: number;
  findings?: number;
  charts?: number;
  confidence?: number;
  iteration?: number;
  warnings?: number;
  error?: string;
  from_cache?: boolean;
}

export interface ErrorEvent {
  message: string;
}
