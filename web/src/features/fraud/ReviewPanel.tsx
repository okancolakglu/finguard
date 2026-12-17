import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import {
  reviewTransaction,
  type Decision,
  type FraudAlert,
  type StaffTransfer,
} from "@/api/endpoints";
import { ApiError } from "@/api/errors";
import { Alert } from "@/design/Alert";
import { Button } from "@/design/Button";
import { Card } from "@/design/Card";
import { ErrorAlert } from "@/design/ErrorAlert";
import { TextArea } from "@/design/Field";
import { useUser } from "@/features/auth/AuthProvider";

const NOTE_MAX = 500;

export function ReviewPanel({
  alert,
  transaction,
}: {
  alert: FraudAlert;
  transaction: StaffTransfer;
}) {
  const user = useUser();
  const queryClient = useQueryClient();
  const [note, setNote] = useState("");
  const [approveBlocked, setApproveBlocked] = useState(false);

  const mutation = useMutation({
    mutationFn: (decision: Decision) => reviewTransaction(transaction.id, decision, note.trim()),
    onSuccess: async () => {
      setNote("");
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["alert"] }),
        queryClient.invalidateQueries({ queryKey: ["alerts"] }),
        queryClient.invalidateQueries({ queryKey: ["fraud-stats"] }),
      ]);
    },
    onError: async (error) => {
      if (!(error instanceof ApiError)) return;
      // Frozen account: settling is impossible, rejecting (releasing the hold) still works.
      if (error.code === "settlement_blocked") setApproveBlocked(true);
      if (
        error.code === "transaction_already_reviewed" ||
        error.code === "transaction_not_reviewable"
      ) {
        await queryClient.invalidateQueries({ queryKey: ["alert"] });
      }
    },
  });

  const reviewable = transaction.status === "FLAGGED" && alert.review_status === "OPEN";
  const ownTransfer = transaction.initiated_by === user.id;
  const result = mutation.data?.transaction.status;

  return (
    <Card title="Decision">
      <div aria-live="polite">
        {result !== undefined && (
          <Alert
            tone={result === "COMPLETED" ? "ok" : "bad"}
            title={result === "COMPLETED" ? "Approved: settled" : "Rejected: hold released"}
          >
            {mutation.data?.already_reviewed
              ? "It had already been decided; nothing changed."
              : "Recorded with your note."}
          </Alert>
        )}
      </div>

      {!reviewable && result === undefined && (
        <Alert tone="info" title="Already reviewed">
          This transfer is {transaction.status.toLowerCase()} and its alert is{" "}
          {alert.review_status.toLowerCase()}. No decision is needed.
        </Alert>
      )}

      {reviewable && ownTransfer && (
        <Alert tone="hold" title="Four-eyes rule">
          You started this transfer, so another analyst must review it.
        </Alert>
      )}

      {reviewable && !ownTransfer && result === undefined && (
        <form
          className="flex flex-col gap-3"
          onSubmit={(event) => {
            event.preventDefault();
          }}
        >
          <TextArea
            label="Review note (required)"
            value={note}
            maxLength={NOTE_MAX}
            onChange={(event) => {
              setNote(event.target.value);
            }}
            hint={`${note.length}/${NOTE_MAX}`}
          />
          {mutation.error instanceof ApiError && <ErrorAlert error={mutation.error} />}
          <div className="flex gap-2">
            <Button
              variant="primary"
              disabled={note.trim() === "" || mutation.isPending || approveBlocked}
              onClick={() => {
                mutation.mutate("approve");
              }}
            >
              Approve
            </Button>
            <Button
              variant="reject"
              disabled={note.trim() === "" || mutation.isPending}
              onClick={() => {
                mutation.mutate("reject");
              }}
            >
              Reject
            </Button>
          </div>
          <p className="text-small text-muted">
            Approve releases the hold and settles. Reject releases the hold, nothing moves.
          </p>
        </form>
      )}
    </Card>
  );
}
