import { useInfiniteQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";

import { listAlerts, type AlertFilters, type ReviewStatus } from "@/api/endpoints";
import { ApiError } from "@/api/errors";
import { queryKeys } from "@/api/queryKeys";
import { ReviewStatusBadge, ScoreBadge } from "@/design/Badge";
import { Card } from "@/design/Card";
import { ErrorAlert } from "@/design/ErrorAlert";
import { Select } from "@/design/Field";
import { Chip, EmptyState, LoadMore, PageHeader, Skeleton } from "@/design/misc";
import { relativeTime, shortId } from "@/lib/format";

import { DATE_RANGES, rangeStart, RULES } from "./rules";

const STATUSES: [ReviewStatus | null, string][] = [
  [null, "All"],
  ["OPEN", "Open"],
  ["CONFIRMED", "Confirmed fraud"],
  ["DISMISSED", "Dismissed"],
  ["EXPIRED", "Expired"],
];

export function AlertQueue() {
  const [reviewStatus, setReviewStatus] = useState<ReviewStatus | null>("OPEN");
  const [ruleCode, setRuleCode] = useState<string | null>(null);
  const [range, setRange] = useState("all");
  // The start of the range is fixed when the filter is chosen, so the query key is stable.
  const from = useMemo(() => rangeStart(range), [range]);
  const filters: AlertFilters = { reviewStatus, ruleCode, from };

  const pages = useInfiniteQuery({
    queryKey: queryKeys.alerts(filters),
    queryFn: ({ pageParam, signal }) => listAlerts(filters, pageParam, signal),
    initialPageParam: null as string | null,
    getNextPageParam: (page) => page.next_cursor,
  });
  const alerts = pages.data?.pages.flatMap((page) => page.items) ?? [];

  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader
        title="Fraud queue"
        subtitle="Alerts, newest first. Open alerts hold funds until someone decides."
      />
      <Card className="mb-4">
        <div className="flex flex-wrap gap-2" role="group" aria-label="Review status">
          {STATUSES.map(([value, label]) => (
            <Chip
              key={label}
              pressed={reviewStatus === value}
              onClick={() => {
                setReviewStatus(value);
              }}
            >
              {label}
            </Chip>
          ))}
        </div>
        <div className="mt-4 grid max-w-md grid-cols-2 gap-3">
          <Select
            label="Rule"
            value={ruleCode ?? ""}
            onChange={(event) => {
              setRuleCode(event.target.value || null);
            }}
          >
            <option value="">All rules</option>
            {Object.entries(RULES).map(([code, name]) => (
              <option key={code} value={code}>
                {name}
              </option>
            ))}
          </Select>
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
      </Card>

      <Card>
        {pages.isPending && <Skeleton label="Loading alerts" />}
        {pages.error instanceof ApiError && <ErrorAlert error={pages.error} />}
        {pages.data && alerts.length === 0 && (
          <EmptyState title="No alerts">Nothing matches these filters.</EmptyState>
        )}
        {alerts.length > 0 && (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[720px] text-left">
              <caption className="sr-only">Fraud alerts</caption>
              <thead className="text-small text-muted">
                <tr className="border-b border-line">
                  <th scope="col" className="py-2 pr-3 font-semibold">
                    Score
                  </th>
                  <th scope="col" className="py-2 pr-3 font-semibold">
                    Rule
                  </th>
                  <th scope="col" className="py-2 pr-3 font-semibold">
                    Review status
                  </th>
                  <th scope="col" className="py-2 pr-3 font-semibold">
                    Created
                  </th>
                  <th scope="col" className="py-2 pr-3 font-semibold">
                    Transaction
                  </th>
                  <th scope="col" className="py-2 font-semibold">
                    <span className="sr-only">Action</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {alerts.map((alert) => (
                  <tr key={alert.id} className="border-b border-line last:border-0">
                    <td className="py-3 pr-3">
                      <ScoreBadge score={alert.score} />
                    </td>
                    <td className="py-3 pr-3 font-mono text-small">{alert.rule_code}</td>
                    <td className="py-3 pr-3">
                      <ReviewStatusBadge status={alert.review_status} />
                    </td>
                    <td className="py-3 pr-3 text-muted">{relativeTime(alert.created_at)}</td>
                    <td className="py-3 pr-3 font-mono text-small text-muted">
                      {shortId(alert.transaction_id)}
                    </td>
                    <td className="py-3 text-right">
                      <Link
                        to={`/fraud/alerts/${alert.id}`}
                        className="inline-flex h-9 items-center rounded-field border border-line px-3 font-medium hover:bg-surface2"
                        aria-label={`Review alert ${shortId(alert.id)}`}
                      >
                        Review
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {pages.data && (
          <LoadMore
            shown={alerts.length}
            hasMore={pages.hasNextPage}
            loading={pages.isFetchingNextPage}
            onLoad={() => void pages.fetchNextPage()}
          />
        )}
      </Card>
    </div>
  );
}
