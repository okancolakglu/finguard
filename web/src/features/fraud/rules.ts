export const RULES: Record<string, string> = {
  VELOCITY: "Velocity",
  MULTI_LOCATION: "Multiple locations",
  AMOUNT_ANOMALY: "Amount anomaly",
  NEW_RECIPIENT_LARGE_AMOUNT: "New recipient, large amount",
};

export function ruleName(code: string): string {
  return RULES[code] ?? code;
}

/** Rule details are free-form key/values from the engine; shown as "key value · …". */
export function describeDetails(details: Record<string, unknown>): string {
  return Object.entries(details)
    .filter(([key]) => key !== "rule_error")
    .map(([key, value]) => `${key.replaceAll("_", " ")} ${formatValue(value)}`)
    .join(" · ");
}

function formatValue(value: unknown): string {
  if (value === null || value === undefined) return "—";
  if (typeof value === "string" || typeof value === "number" || typeof value === "boolean") {
    return String(value);
  }
  return JSON.stringify(value);
}

export function ruleError(details: Record<string, unknown>): string | null {
  const error = details.rule_error;
  return error === undefined || error === null ? null : formatValue(error);
}

export const DATE_RANGES: [string, string, number | null][] = [
  ["all", "All time", null],
  ["24h", "Last 24 hours", 24],
  ["7d", "Last 7 days", 24 * 7],
  ["30d", "Last 30 days", 24 * 30],
];

export function rangeStart(range: string, now: number = Date.now()): string | null {
  const hours = DATE_RANGES.find(([id]) => id === range)?.[2] ?? null;
  return hours === null ? null : new Date(now - hours * 3_600_000).toISOString();
}
