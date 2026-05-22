"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { AlertCircle, Sparkles } from "lucide-react";
import { Card, CardContent } from "@/components/ui/card";
import { QueryBar } from "@/components/QueryBar";
import { AgentPipeline } from "@/components/AgentPipeline";
import { ResultPanel } from "@/components/ResultPanel";
import { pingHealth, streamQuery } from "@/lib/api";
import type { ProgressEvent, QueryResponse } from "@/lib/types";

const EXAMPLE_QUERIES = [
  "What was the total Q3 2025 revenue by region in Asia?",
  "What supply chain risks were identified in Asia during Q3 2025?",
  "Analyze Q3 sales performance in Asia and cross-reference it with supply chain delays.",
];

export default function Home() {
  const [query, setQuery] = useState<string | null>(null);
  const [events, setEvents] = useState<ProgressEvent[]>([]);
  const [result, setResult] = useState<QueryResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [active, setActive] = useState(false);
  const controllerRef = useRef<AbortController | null>(null);

  // Wake the backend on page load. On Render free tier the service sleeps
  // after 15 min idle and takes ~30s to wake. Firing a cheap health check
  // when the page loads means by the time the user types and submits a
  // query, the backend is already warm.
  useEffect(() => {
    pingHealth().catch(() => {
      // Silently swallow — if the backend is down, the first real query
      // will surface the error properly.
    });
  }, []);

  const handleSubmit = useCallback((q: string) => {
    // Cancel any in-flight stream
    controllerRef.current?.abort();

    setQuery(q);
    setEvents([]);
    setResult(null);
    setError(null);
    setActive(true);

    controllerRef.current = streamQuery(q, {
      onProgress: (ev) => {
        setEvents((prev) => [...prev, ev]);
      },
      onResult: (res) => {
        setResult(res);
      },
      onError: (msg) => {
        setError(msg);
        setActive(false);
      },
      onDone: () => {
        setActive(false);
      },
    });
  }, []);

  return (
    <main className="min-h-screen">
      <div className="container max-w-5xl py-8 sm:py-12 space-y-6">
        {/* Header */}
        <header className="space-y-2">
          <div className="flex items-center gap-2">
            <div className="p-2 rounded-lg bg-primary/10">
              <Sparkles className="h-5 w-5 text-primary" />
            </div>
            <h1 className="text-2xl sm:text-3xl font-semibold tracking-tight">
              Enterprise Knowledge Orchestrator
            </h1>
          </div>
          <p className="text-muted-foreground">
            Ask questions across your ERP database and document repositories.
            Multi-agent reasoning with self-verification.
          </p>
        </header>

        {/* Query bar */}
        <Card>
          <CardContent className="pt-6">
            <QueryBar onSubmit={handleSubmit} loading={active} />

            {/* Example query chips, shown only when nothing is happening */}
            {!query && (
              <div className="mt-4 flex flex-wrap gap-2">
                <span className="text-xs text-muted-foreground self-center">
                  Try:
                </span>
                {EXAMPLE_QUERIES.map((eq) => (
                  <button
                    key={eq}
                    onClick={() => handleSubmit(eq)}
                    className="text-xs px-3 py-1.5 rounded-full border bg-background hover:bg-accent transition-colors text-left max-w-md truncate"
                    title={eq}
                  >
                    {eq}
                  </button>
                ))}
              </div>
            )}
          </CardContent>
        </Card>

        {/* Pipeline visualization — shown whenever a query is in flight or has completed */}
        {query && (events.length > 0 || active) && (
          <Card>
            <CardContent className="pt-6">
              <div className="mb-3 flex items-center justify-between">
                <span className="text-xs font-medium text-muted-foreground uppercase tracking-wide">
                  Agent Pipeline
                </span>
                {active && (
                  <span className="text-xs text-primary animate-pulse">
                    processing…
                  </span>
                )}
              </div>
              <AgentPipeline events={events} active={active} />
            </CardContent>
          </Card>
        )}

        {/* Error state */}
        {error && (
          <Card className="border-destructive/40 bg-destructive/5">
            <CardContent className="pt-6 flex gap-3 items-start">
              <AlertCircle className="h-5 w-5 text-destructive flex-shrink-0 mt-0.5" />
              <div className="text-sm">
                <div className="font-medium text-destructive mb-1">
                  Something went wrong
                </div>
                <div className="text-muted-foreground">{error}</div>
                <div className="text-xs text-muted-foreground mt-2">
                  Make sure the backend is running on{" "}
                  <code className="px-1 py-0.5 rounded bg-muted">
                    http://localhost:8000
                  </code>
                  .
                </div>
              </div>
            </CardContent>
          </Card>
        )}

        {/* Results */}
        {result && <ResultPanel result={result} />}
      </div>
    </main>
  );
}
