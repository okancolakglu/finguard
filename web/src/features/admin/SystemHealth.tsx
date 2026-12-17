import { useQuery } from "@tanstack/react-query";

import { getHealth } from "@/api/endpoints";
import { ApiError } from "@/api/errors";
import { Badge } from "@/design/Badge";
import { Button } from "@/design/Button";
import { Card } from "@/design/Card";
import { ErrorAlert } from "@/design/ErrorAlert";
import { Skeleton } from "@/design/misc";

const COMPONENTS: [string, string][] = [
  ["database", "PostgreSQL"],
  ["redis", "Redis"],
  ["migrations", "Migrations at head"],
];

/** Liveness and readiness exactly as the probes report them. */
export function SystemHealth() {
  const health = useQuery({
    queryKey: ["health"],
    queryFn: ({ signal }) => getHealth(signal),
    refetchInterval: 15_000,
  });
  const data = health.data;

  return (
    <Card
      title="System health"
      actions={
        <Button size="sm" onClick={() => void health.refetch()} disabled={health.isFetching}>
          Refresh
        </Button>
      }
    >
      {health.isPending && <Skeleton label="Checking health" />}
      {health.error instanceof ApiError && <ErrorAlert error={health.error} />}
      {data && (
        <>
          <p className="mb-3 flex flex-wrap items-center gap-2">
            <Badge tone={data.live ? "ok" : "bad"} glyph={data.live ? "✓" : "✕"}>
              {data.live ? "live" : "not live"}
            </Badge>
            <span className="text-muted">
              readiness:{" "}
              <span className="font-mono font-semibold text-ink">{data.ready.status}</span>
            </span>
          </p>
          <ul className="divide-y divide-line">
            {COMPONENTS.map(([key, label]) => {
              const up = data.ready.checks[key] === "up";
              return (
                <li key={key} className="flex items-center justify-between py-3">
                  <span className="font-semibold">{label}</span>
                  <Badge tone={up ? "ok" : "bad"} glyph={up ? "✓" : "✕"}>
                    {up ? "Healthy" : "Down"}
                  </Badge>
                </li>
              );
            })}
          </ul>
          <p className="mt-2 text-small text-muted">Refreshes every 15 seconds.</p>
        </>
      )}
    </Card>
  );
}
