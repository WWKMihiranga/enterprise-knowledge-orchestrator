"use client";

import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import {
  AlertTriangle,
  BarChart3,
  CheckCircle2,
  Clock,
  FileText,
  Layers,
  Lightbulb,
  Zap,
} from "lucide-react";
import type { QueryResponse } from "@/lib/types";
import { ChartRenderer } from "@/components/ChartRenderer";

interface ResultPanelProps {
  result: QueryResponse;
}

function confidenceColor(score: number): "success" | "secondary" | "destructive" {
  if (score >= 0.85) return "success";
  if (score >= 0.7) return "secondary";
  return "destructive";
}

export function ResultPanel({ result }: ResultPanelProps) {
  const meta = result.metadata;
  const charts = result.charts || [];
  const sqlRows = result.data?.sql_results || [];
  const ragFindings = result.data?.rag_findings || [];
  const findings = result.key_findings || [];
  const warnings = result.quality_warnings || [];

  return (
    <div className="space-y-4">
      {/* Quality warnings — shown prominently when present */}
      {warnings.length > 0 && (
        <Card className="border-amber-500/40 bg-amber-500/5">
          <CardHeader className="pb-3">
            <CardTitle className="flex items-center gap-2 text-base text-amber-700 dark:text-amber-400">
              <AlertTriangle className="h-4 w-4" />
              Quality Warnings
            </CardTitle>
            <CardDescription>
              The post-check detected potential inconsistencies. Use the
              underlying data table below to verify.
            </CardDescription>
          </CardHeader>
          <CardContent className="pt-0">
            <ul className="space-y-1.5 text-sm">
              {warnings.map((w, i) => (
                <li key={i} className="text-amber-900 dark:text-amber-200">
                  • {w}
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      )}

      {/* Executive Summary */}
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Lightbulb className="h-5 w-5 text-amber-500" />
            Executive Summary
          </CardTitle>
        </CardHeader>
        <CardContent>
          <p className="text-base leading-relaxed">{result.summary}</p>
        </CardContent>
      </Card>

      {/* Key Findings */}
      {findings.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <CheckCircle2 className="h-5 w-5 text-emerald-500" />
              Key Findings
            </CardTitle>
          </CardHeader>
          <CardContent>
            <ul className="space-y-2">
              {findings.map((finding, i) => (
                <li key={i} className="flex gap-3 items-start text-sm">
                  <span className="flex-shrink-0 inline-flex items-center justify-center h-5 w-5 rounded-full bg-primary/10 text-primary text-xs font-semibold mt-0.5">
                    {i + 1}
                  </span>
                  <span className="leading-relaxed">{finding}</span>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      )}

      {/* Charts */}
      {charts.length > 0 && sqlRows.length > 0 && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          {charts.map((spec, i) => (
            <Card key={i}>
              <CardHeader>
                <CardTitle className="flex items-center gap-2 text-base">
                  <BarChart3 className="h-4 w-4 text-primary" />
                  {spec.title}
                </CardTitle>
              </CardHeader>
              <CardContent>
                <ChartRenderer spec={spec} data={sqlRows} />
              </CardContent>
            </Card>
          ))}
        </div>
      )}

      {/* Source Documents */}
      {ragFindings.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <FileText className="h-5 w-5 text-blue-500" />
              Source Documents
            </CardTitle>
            <CardDescription>
              Excerpts retrieved from internal reports
            </CardDescription>
          </CardHeader>
          <CardContent>
            <div className="space-y-3">
              {ragFindings.map((f, i) => (
                <div
                  key={i}
                  className="rounded-md border bg-muted/40 p-3 text-sm"
                >
                  <div className="flex items-center gap-2 mb-1.5">
                    <Badge variant="outline" className="font-mono text-xs">
                      {f.source}
                    </Badge>
                    {f.page !== null && f.page !== undefined && (
                      <span className="text-xs text-muted-foreground">
                        page {f.page}
                      </span>
                    )}
                  </div>
                  <p className="leading-relaxed text-muted-foreground">
                    {f.snippet}
                  </p>
                </div>
              ))}
            </div>
          </CardContent>
        </Card>
      )}

      {/* Raw SQL Results */}
      {sqlRows.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <Layers className="h-4 w-4 text-muted-foreground" />
              Underlying Data ({sqlRows.length} rows)
            </CardTitle>
          </CardHeader>
          <CardContent>
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b">
                    {Object.keys(sqlRows[0]).map((k) => (
                      <th
                        key={k}
                        className="text-left py-2 px-3 font-medium text-muted-foreground"
                      >
                        {k}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {sqlRows.map((row, i) => (
                    <tr key={i} className="border-b last:border-0">
                      {Object.keys(sqlRows[0]).map((k) => (
                        <td key={k} className="py-2 px-3">
                          {typeof row[k] === "number"
                            ? (row[k] as number).toLocaleString()
                            : String(row[k] ?? "")}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </CardContent>
        </Card>
      )}

      {/* Metadata footer */}
      {meta && (
        <Card>
          <CardContent className="pt-6">
            <div className="flex flex-wrap gap-2 items-center text-sm">
              <Badge variant={confidenceColor(meta.confidence_score)}>
                Confidence {(meta.confidence_score * 100).toFixed(0)}%
              </Badge>
              <Badge variant="outline">
                <Clock className="h-3 w-3 mr-1" />
                {(meta.duration_ms / 1000).toFixed(1)}s
              </Badge>
              <Badge variant="outline">
                {meta.iterations} iteration{meta.iterations === 1 ? "" : "s"}
              </Badge>
              {meta.cache_hit && (
                <Badge variant="success">
                  <Zap className="h-3 w-3 mr-1" />
                  cache hit
                </Badge>
              )}
              <div className="text-xs text-muted-foreground ml-2">
                Agents: {meta.agents_used.join(" → ")}
              </div>
            </div>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
