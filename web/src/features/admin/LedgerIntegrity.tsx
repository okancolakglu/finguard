import { useMutation } from "@tanstack/react-query";

import { verifyLedger } from "@/api/endpoints";
import { ApiError } from "@/api/errors";
import { Alert } from "@/design/Alert";
import { Button } from "@/design/Button";
import { Card } from "@/design/Card";
import { ErrorAlert } from "@/design/ErrorAlert";
import { MoneyText } from "@/design/MoneyText";
import { formatDateTime, shortId } from "@/lib/format";

export function LedgerIntegrity() {
  const check = useMutation({
    mutationFn: async () => ({ report: await verifyLedger(), at: new Date().toISOString() }),
  });
  const result = check.data;

  return (
    <Card title="Ledger integrity">
      <div aria-live="polite">
        {result === undefined && !check.isPending && (
          <Alert tone="info" title="Not checked yet">
            Proves Σ credits − Σ debits = balance for every account.
          </Alert>
        )}
        {check.isPending && <Alert tone="info" title="Checking every account…" />}
        {result?.report.healthy === true && (
          <Alert tone="ok" title="Healthy: 0 discrepancies">
            Every balance equals its ledger. Checked {formatDateTime(result.at)}.
          </Alert>
        )}
        {result?.report.healthy === false && (
          <Alert tone="bad" title={`${result.report.discrepancies.length} discrepancies`}>
            <ul className="mt-2 flex flex-col gap-1 text-ink">
              {result.report.discrepancies.map((item, index) => (
                <li
                  key={`${item.kind}-${item.subject_id ?? index}`}
                  className="font-mono text-small"
                >
                  {item.kind} {item.subject_id ? shortId(item.subject_id) : ""}: expected{" "}
                  <MoneyText value={item.expected} />, actual <MoneyText value={item.actual} />
                </li>
              ))}
            </ul>
          </Alert>
        )}
      </div>
      {check.error instanceof ApiError && <ErrorAlert error={check.error} />}
      <Button
        variant="primary"
        className="mt-4"
        disabled={check.isPending}
        onClick={() => {
          check.mutate();
        }}
      >
        Run integrity check
      </Button>
    </Card>
  );
}
