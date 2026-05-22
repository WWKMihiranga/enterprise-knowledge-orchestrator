"use client";

import { CheckCircle2, Circle, Loader2 } from "lucide-react";
import type { AgentStage, ProgressEvent } from "@/lib/types";
import { cn } from "@/lib/utils";

interface AgentPipelineProps {
  events: ProgressEvent[];
  active: boolean;
}

interface StageDef {
  id: AgentStage;
  label: string;
  description: string;
}

const STAGES: StageDef[] = [
  { id: "router",      label: "Router",      description: "Classifying query" },
  { id: "sql_agent",   label: "SQL Agent",   description: "Querying database" },
  { id: "rag_agent",   label: "RAG Agent",   description: "Searching documents" },
  { id: "synthesizer", label: "Synthesizer", description: "Merging findings" },
  { id: "evaluator",   label: "Evaluator",   description: "Checking confidence" },
];

type StageStatus = "pending" | "active" | "done" | "skipped";

function computeStatuses(events: ProgressEvent[], active: boolean): Record<AgentStage, StageStatus> {
  const status: Record<AgentStage, StageStatus> = {
    router: "pending",
    sql_agent: "pending",
    rag_agent: "pending",
    synthesizer: "pending",
    evaluator: "pending",
  };

  // Walk events in order; later events override earlier statuses (for loops)
  for (const e of events) {
    if (e.status === "started") {
      status[e.stage] = "active";
    } else if (e.status === "finished") {
      status[e.stage] = "done";
    }
  }

  // Infer skipped stages: if route was decided and a stage didn't fire by the
  // time something downstream did, mark it skipped.
  const routeEvent = events.find(
    (e) => e.stage === "router" && e.status === "finished",
  );
  if (routeEvent?.route === "sql_only" && status.rag_agent === "pending") {
    status.rag_agent = "skipped";
  }
  if (routeEvent?.route === "rag_only" && status.sql_agent === "pending") {
    status.sql_agent = "skipped";
  }

  // If the stream has ended (active === false), any remaining "pending" is
  // either skipped or never reached — show as skipped so the UI doesn't look stuck.
  if (!active) {
    for (const key of Object.keys(status) as AgentStage[]) {
      if (status[key] === "pending") status[key] = "skipped";
      if (status[key] === "active") status[key] = "done";
    }
  }

  return status;
}

function getStageDetail(events: ProgressEvent[], stage: AgentStage): string | null {
  // Use the most recent "finished" event for this stage
  const finished = [...events]
    .reverse()
    .find((e) => e.stage === stage && e.status === "finished");
  if (!finished) return null;

  switch (stage) {
    case "router":
      return finished.route ? `route: ${finished.route}` : null;
    case "sql_agent":
      return finished.rows !== undefined ? `${finished.rows} rows` : null;
    case "rag_agent":
      return finished.chunks !== undefined ? `${finished.chunks} chunks` : null;
    case "synthesizer":
      return finished.findings !== undefined
        ? `${finished.findings} findings, ${finished.charts ?? 0} charts`
        : null;
    case "evaluator":
      return finished.confidence !== undefined
        ? `confidence ${(finished.confidence * 100).toFixed(0)}%`
        : null;
  }
}

export function AgentPipeline({ events, active }: AgentPipelineProps) {
  const statuses = computeStatuses(events, active);

  return (
    <div className="flex flex-wrap items-stretch gap-2 sm:gap-3 w-full">
      {STAGES.map((stage, idx) => {
        const status = statuses[stage.id];
        const detail = getStageDetail(events, stage.id);

        return (
          <div
            key={stage.id}
            className={cn(
              "flex-1 min-w-[140px] rounded-lg border px-3 py-2.5 transition-all",
              status === "active" && "border-primary bg-primary/5 shadow-sm",
              status === "done" && "border-emerald-500/30 bg-emerald-500/5",
              status === "skipped" && "border-dashed opacity-50",
              status === "pending" && "border-dashed",
            )}
          >
            <div className="flex items-center gap-2">
              {status === "active" && (
                <Loader2 className="h-4 w-4 animate-spin text-primary" />
              )}
              {status === "done" && (
                <CheckCircle2 className="h-4 w-4 text-emerald-600 dark:text-emerald-400" />
              )}
              {(status === "pending" || status === "skipped") && (
                <Circle className="h-4 w-4 text-muted-foreground" />
              )}
              <span className="font-medium text-sm">{stage.label}</span>
              <span className="text-xs text-muted-foreground ml-auto">
                {idx + 1}
              </span>
            </div>
            <div className="text-xs text-muted-foreground mt-1 ml-6">
              {detail || (status === "skipped" ? "skipped" : stage.description)}
            </div>
          </div>
        );
      })}
    </div>
  );
}
