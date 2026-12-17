import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";

import { getAlert, type RuleResult } from "@/api/endpoints";
import { ApiError } from "@/api/errors";
import { queryKeys } from "@/api/queryKeys";
import { Badge, ReviewStatusBadge, ScoreBadge, TransferStatusBadge } from "@/design/Badge";
import { Card } from "@/design/Card";
import { CopyId } from "@/design/CopyId";
import { cx } from "@/design/cx";
import { ErrorAlert } from "@/design/ErrorAlert";
import { KeyValue, Skeleton } from "@/design/misc";
import { MoneyText } from "@/design/MoneyText";
import { formatDateTime, shortId } from "@/lib/format";

import { ReviewPanel } from "./ReviewPanel";
import { describeDetails, ruleError, ruleName } from "./rules";

export function AlertDetail() {
  const { alertId = "" } = useParams();
  const detail = useQuery({
    queryKey: queryKeys.alert(alertId),
    queryFn: ({ signal }) => getAlert(alertId, signal),
  });

  if (detail.isPending) return <Skeleton label="Loading alert" />;
  if (detail.error instanceof ApiError) return <ErrorAlert error={detail.error} />;
  if (!detail.data) return null;
  const { alert, transaction, rule_results: rules } = detail.data;
  const related = detail.data.related_alerts.filter((sibling) => sibling.id !== alert.id);

  return (
    <div className="mx-auto max-w-6xl">
      <Link to="/fraud" className="text-accent hover:underline">
        ← Fraud queue
      </Link>
      <div className="mb-6 mt-3 flex flex-wrap items-center justify-between gap-3">
        <h1 className="flex flex-wrap items-center gap-3 text-title">
          Alert {shortId(alert.id)} <ReviewStatusBadge status={alert.review_status} />
        </h1>
        {transaction.fraud_decision !== null && (
          <Badge
            tone={
              transaction.fraud_decision === "APPROVED"
                ? "ok"
                : transaction.fraud_decision === "FLAGGED"
                  ? "hold"
                  : "bad"
            }
            glyph="!"
          >
            Engine decision: {transaction.fraud_decision} · score {transaction.fraud_score}
          </Badge>
        )}
      </div>

      <div className="grid gap-4 lg:grid-cols-[1fr_340px]">
        <div className="flex flex-col gap-4">
          <Card title="Transaction">
            <dl className="grid gap-4 sm:grid-cols-2">
              <KeyValue label="Amount">
                <MoneyText
                  value={transaction.amount}
                  currency={transaction.currency}
                  className="text-[24px]"
                />
              </KeyValue>
              <KeyValue label="Transaction">
                <CopyId
                  value={transaction.id}
                  label="transaction ID"
                  display={shortId(transaction.id)}
                />
              </KeyValue>
              <KeyValue label="From → To">
                <span className="font-mono text-small">
                  {shortId(transaction.source_account_id)} →{" "}
                  {shortId(transaction.destination_account_id)}
                </span>
              </KeyValue>
              <KeyValue label="Signals">
                <span className="font-mono text-small">
                  {[transaction.location_country, transaction.ip_address, transaction.device_id]
                    .map((value) => value ?? "—")
                    .join(" · ")}
                </span>
              </KeyValue>
              <KeyValue label="Status">
                <TransferStatusBadge status={transaction.status} />
              </KeyValue>
              <KeyValue label="Initiated by">
                <span className="font-mono text-small">{shortId(transaction.initiated_by)}</span>
              </KeyValue>
            </dl>
          </Card>

          <section aria-labelledby="rules-heading">
            <h2 id="rules-heading" className="mb-3 text-heading">
              Rule breakdown
            </h2>
            <div className="grid gap-4 sm:grid-cols-2">
              {rules.map((rule) => (
                <RuleCard key={rule.code} rule={rule} />
              ))}
            </div>
          </section>

          {related.length > 0 && (
            <Card title="Sibling alerts on this transaction">
              <ul className="divide-y divide-line">
                {related.map((sibling) => (
                  <li key={sibling.id} className="flex items-center justify-between gap-3 py-2">
                    <Link
                      to={`/fraud/alerts/${sibling.id}`}
                      className="font-mono text-small hover:underline"
                    >
                      {sibling.rule_code}
                    </Link>
                    <span className="flex items-center gap-2">
                      <ScoreBadge score={sibling.score} />
                      <ReviewStatusBadge status={sibling.review_status} />
                    </span>
                  </li>
                ))}
              </ul>
            </Card>
          )}
        </div>

        <div>
          <ReviewPanel alert={alert} transaction={transaction} />
          {alert.reviewed_at !== null && (
            <Card className="mt-4" title="Review">
              <dl className="flex flex-col gap-3">
                <KeyValue label="Reviewed by">
                  <span className="font-mono text-small">
                    {alert.reviewed_by ? shortId(alert.reviewed_by) : "—"}
                  </span>
                </KeyValue>
                <KeyValue label="Reviewed at">{formatDateTime(alert.reviewed_at)}</KeyValue>
                <KeyValue label="Note">{alert.review_note ?? "—"}</KeyValue>
              </dl>
            </Card>
          )}
        </div>
      </div>
    </div>
  );
}

function RuleCard({ rule }: { rule: RuleResult }) {
  const error = ruleError(rule.details);
  const state = error !== null ? "error" : rule.triggered ? "triggered" : "miss";
  const text = describeDetails(rule.details);
  return (
    <article
      className={cx(
        "rounded-card border p-4",
        state === "triggered" ? "border-hold-fg bg-hold-bg" : "border-line bg-surface",
      )}
    >
      <div className="flex items-center justify-between gap-2">
        <h3 className="text-heading">{ruleName(rule.code)}</h3>
        <Badge
          tone={state === "triggered" ? "hold" : state === "error" ? "neutral" : "ok"}
          glyph={state === "triggered" ? "!" : state === "error" ? "?" : "✓"}
          className="font-mono"
        >
          {rule.score}
        </Badge>
      </div>
      <p className="mt-1 font-mono text-small text-muted">{rule.code}</p>
      {error !== null ? (
        <p className="mt-2">rule_error: {error}. Failed open, contributed 0.</p>
      ) : (
        <p className="mt-2 break-words">
          {text || (rule.triggered ? "Triggered" : "Not triggered")}
        </p>
      )}
      <p className="mt-2 font-semibold">
        {state === "triggered" ? "Triggered" : state === "error" ? "Rule error" : "No match"}
      </p>
    </article>
  );
}
