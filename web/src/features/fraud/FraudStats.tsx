import { useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { Bar, BarChart, LabelList, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { getFraudStats } from "@/api/endpoints";
import { ApiError } from "@/api/errors";
import { queryKeys } from "@/api/queryKeys";
import { Card } from "@/design/Card";
import { ErrorAlert } from "@/design/ErrorAlert";
import { Select } from "@/design/Field";
import { PageHeader, Skeleton } from "@/design/misc";
import { useTheme } from "@/lib/theme";

import { DATE_RANGES, rangeStart, ruleName } from "./rules";

interface Datum {
  label: string;
  value: number;
  /** CSS variable of the bar colour. */
  color: string;
}

// Decisions and review states are money status, so they use the reserved status colours
// and carry a glyph in their label. Rules are one series: a single accent colour.
const DECISIONS: [string, string, string][] = [
  ["APPROVED", "✓ Approved", "--gfg"],
  ["FLAGGED", "! Flagged", "--afg"],
  ["REJECTED", "✕ Rejected", "--rfg"],
];
const REVIEWS: [string, string, string][] = [
  ["OPEN", "! Open", "--afg"],
  ["CONFIRMED", "✕ Confirmed fraud", "--rfg"],
  ["DISMISSED", "✓ Dismissed", "--gfg"],
  ["EXPIRED", "– Expired", "--xfg"],
];

function fromCounts(counts: Record<string, number>, order: [string, string, string][]): Datum[] {
  return order.map(([key, label, color]) => ({ label, value: counts[key] ?? 0, color }));
}

export function FraudStats() {
  const [range, setRange] = useState("7d");
  const from = useMemo(() => rangeStart(range), [range]);
  const stats = useQuery({
    queryKey: queryKeys.fraudStats(from),
    queryFn: ({ signal }) => getFraudStats(from, signal),
  });
  const data = stats.data;
  const total = data ? Object.values(data.by_decision).reduce((sum, count) => sum + count, 0) : 0;

  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader
        title="Fraud stats"
        subtitle="How the engine decided, which rules fired, and what reviewers concluded."
      />
      <div className="mb-4 max-w-xs">
        <Select
          label="Date range"
          value={range}
          onChange={(event) => {
            setRange(event.target.value);
          }}
        >
          {DATE_RANGES.map(([id, label]) => (
            <option key={id} value={id}>
              {label}
            </option>
          ))}
        </Select>
      </div>
      {stats.isPending && <Skeleton label="Loading statistics" />}
      {stats.error instanceof ApiError && <ErrorAlert error={stats.error} />}
      {data && (
        <>
          <div className="mb-4 grid gap-4 sm:grid-cols-3">
            <Tile label="Transfers scored" value={total} />
            <Tile label="Flagged for review" value={data.by_decision.FLAGGED ?? 0} />
            <Tile label="Open alerts" value={data.by_review_status.OPEN ?? 0} />
          </div>
          <div className="grid gap-4 lg:grid-cols-2">
            <ChartCard title="Engine decisions" data={fromCounts(data.by_decision, DECISIONS)} />
            <ChartCard title="Alert reviews" data={fromCounts(data.by_review_status, REVIEWS)} />
            <ChartCard
              title="Rules that fired"
              data={Object.entries(data.by_rule)
                .sort(([, a], [, b]) => b - a)
                .map(([code, value]) => ({ label: ruleName(code), value, color: "--acc" }))}
            />
          </div>
        </>
      )}
    </div>
  );
}

function Tile({ label, value }: { label: string; value: number }) {
  return (
    <div className="rounded-card border border-line bg-surface p-5 shadow-card">
      <p className="text-muted">{label}</p>
      <p className="mt-1 font-mono text-money tabular">{value}</p>
    </div>
  );
}

const TOKENS = ["--tx", "--ln", "--sf", "--gfg", "--afg", "--rfg", "--xfg", "--acc"] as const;

/** Resolves the colour tokens for the SVG; re-read when the theme switches. */
function useColor(): (name: string) => string {
  const [theme] = useTheme();
  const values = useMemo(() => {
    const style = getComputedStyle(document.documentElement);
    return new Map(TOKENS.map((name) => [name as string, style.getPropertyValue(name).trim()]));
    // `theme` is the trigger: switching it changes what the variables resolve to.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [theme]);
  return (name) => values.get(name) || "currentColor";
}

function ChartCard({ title, data }: { title: string; data: Datum[] }) {
  const color = useColor();
  return (
    <Card title={title}>
      {data.length === 0 || data.every((datum) => datum.value === 0) ? (
        <p className="py-8 text-center text-muted">No data in this range.</p>
      ) : (
        <div className="h-[220px]" aria-hidden="true">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart
              data={data.map((datum) => ({ ...datum, fill: color(datum.color) }))}
              layout="vertical"
              margin={{ left: 8, right: 40 }}
              barCategoryGap={6}
            >
              <XAxis type="number" hide allowDecimals={false} />
              <YAxis
                type="category"
                dataKey="label"
                width={170}
                tickLine={false}
                axisLine={{ stroke: color("--ln") }}
                tick={{ fill: color("--tx"), fontSize: 13 }}
              />
              <Tooltip
                cursor={{ fill: color("--ln"), opacity: 0.35 }}
                contentStyle={{
                  background: color("--sf"),
                  border: `1px solid ${color("--ln")}`,
                  borderRadius: 10,
                  color: color("--tx"),
                }}
                itemStyle={{ color: color("--tx") }}
                labelStyle={{ color: color("--tx"), fontWeight: 600 }}
                formatter={(value) => [String(value), "Count"]}
              />
              <Bar
                dataKey="value"
                radius={[0, 4, 4, 0]}
                isAnimationActive={false}
                maxBarSize={22}
                stroke={color("--sf")}
                strokeWidth={2}
              >
                <LabelList dataKey="value" position="right" fill={color("--tx")} fontSize={13} />
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}
      <details className="mt-3">
        <summary className="cursor-pointer text-small text-accent">Show as table</summary>
        <table className="mt-2 w-full text-left text-small">
          <caption className="sr-only">{title}</caption>
          <thead>
            <tr className="border-b border-line text-muted">
              <th scope="col" className="py-1">
                Category
              </th>
              <th scope="col" className="py-1 text-right">
                Count
              </th>
            </tr>
          </thead>
          <tbody>
            {data.map((datum) => (
              <tr key={datum.label} className="border-b border-line last:border-0">
                <td className="py-1">{datum.label}</td>
                <td className="py-1 text-right font-mono tabular">{datum.value}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </Card>
  );
}
