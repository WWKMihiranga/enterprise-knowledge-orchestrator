"use client";

import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { ChartSpec } from "@/lib/types";

interface ChartRendererProps {
  spec: ChartSpec;
  data: Record<string, unknown>[];
}

// Pleasant palette inspired by dashboard tools
const COLORS = [
  "hsl(221, 83%, 53%)", // primary blue
  "hsl(142, 71%, 45%)", // emerald
  "hsl(38, 92%, 50%)",  // amber
  "hsl(0, 84%, 60%)",   // red
  "hsl(280, 65%, 60%)", // purple
  "hsl(190, 90%, 50%)", // cyan
];

function coerceNumeric(rows: Record<string, unknown>[], keys: string[]): Record<string, unknown>[] {
  return rows.map((row) => {
    const out: Record<string, unknown> = { ...row };
    for (const k of keys) {
      const v = out[k];
      if (typeof v === "string") {
        const n = Number(v);
        if (!Number.isNaN(n)) out[k] = n;
      }
    }
    return out;
  });
}

export function ChartRenderer({ spec, data }: ChartRendererProps) {
  if (!data || data.length === 0) {
    return (
      <div className="text-sm text-muted-foreground italic">
        No data available for this chart.
      </div>
    );
  }

  const series = spec.series && spec.series.length > 0 ? spec.series : [];
  const xKey = spec.x_axis || Object.keys(data[0])[0];
  const numericData = coerceNumeric(data, series);

  if (spec.type === "bar") {
    return (
      <ResponsiveContainer width="100%" height={320}>
        <BarChart data={numericData} margin={{ top: 10, right: 16, bottom: 8, left: 8 }}>
          <CartesianGrid strokeDasharray="3 3" opacity={0.3} />
          <XAxis dataKey={xKey} tick={{ fontSize: 12 }} />
          <YAxis tick={{ fontSize: 12 }} />
          <Tooltip
            contentStyle={{
              backgroundColor: "hsl(var(--card))",
              border: "1px solid hsl(var(--border))",
              borderRadius: 8,
              fontSize: 13,
            }}
          />
          <Legend wrapperStyle={{ fontSize: 12 }} />
          {series.map((key, i) => (
            <Bar
              key={key}
              dataKey={key}
              fill={COLORS[i % COLORS.length]}
              radius={[4, 4, 0, 0]}
            />
          ))}
        </BarChart>
      </ResponsiveContainer>
    );
  }

  if (spec.type === "line") {
    return (
      <ResponsiveContainer width="100%" height={320}>
        <LineChart data={numericData} margin={{ top: 10, right: 16, bottom: 8, left: 8 }}>
          <CartesianGrid strokeDasharray="3 3" opacity={0.3} />
          <XAxis dataKey={xKey} tick={{ fontSize: 12 }} />
          <YAxis tick={{ fontSize: 12 }} />
          <Tooltip
            contentStyle={{
              backgroundColor: "hsl(var(--card))",
              border: "1px solid hsl(var(--border))",
              borderRadius: 8,
              fontSize: 13,
            }}
          />
          <Legend wrapperStyle={{ fontSize: 12 }} />
          {series.map((key, i) => (
            <Line
              key={key}
              type="monotone"
              dataKey={key}
              stroke={COLORS[i % COLORS.length]}
              strokeWidth={2}
              dot={{ r: 4 }}
            />
          ))}
        </LineChart>
      </ResponsiveContainer>
    );
  }

  if (spec.type === "pie") {
    const valueKey = series[0] || Object.keys(numericData[0]).find((k) => k !== xKey)!;
    return (
      <ResponsiveContainer width="100%" height={320}>
        <PieChart>
          <Tooltip
            contentStyle={{
              backgroundColor: "hsl(var(--card))",
              border: "1px solid hsl(var(--border))",
              borderRadius: 8,
              fontSize: 13,
            }}
          />
          <Legend wrapperStyle={{ fontSize: 12 }} />
          <Pie
            data={numericData}
            dataKey={valueKey}
            nameKey={xKey}
            cx="50%"
            cy="50%"
            outerRadius={100}
            label
          >
            {numericData.map((_, i) => (
              <Cell key={i} fill={COLORS[i % COLORS.length]} />
            ))}
          </Pie>
        </PieChart>
      </ResponsiveContainer>
    );
  }

  return (
    <div className="text-sm text-muted-foreground italic">
      Unknown chart type: {spec.type}
    </div>
  );
}
