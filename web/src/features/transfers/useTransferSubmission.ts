import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useRef, useState } from "react";

import { createTransfer, type Transfer } from "@/api/endpoints";
import { ApiError, networkError } from "@/api/errors";
import { demo } from "@/features/demo/demoStore";
import {
  newAttempt,
  retryAttempt,
  type TransferAttempt,
  type TransferDraft,
} from "@/lib/idempotency";

export interface SubmissionState {
  attempt: TransferAttempt | null;
  transfer: Transfer | null;
  /** Responses served from the idempotency store for this key (no money moved). */
  replays: number;
  error: ApiError | null;
  sending: boolean;
}

const IDLE: SubmissionState = {
  attempt: null,
  transfer: null,
  replays: 0,
  error: null,
  sending: false,
};

/**
 * Owns the Idempotency-Key of a transfer: `submit` starts a new attempt with a new key,
 * `retry` sends the identical request again with the same key, `reset` forgets it.
 */
export function useTransferSubmission() {
  const queryClient = useQueryClient();
  const [state, setState] = useState<SubmissionState>(IDLE);
  const inFlight = useRef(false);

  const send = useCallback(
    async (attempt: TransferAttempt, previous: SubmissionState) => {
      if (inFlight.current) return;
      inFlight.current = true;
      setState({ ...previous, attempt, error: null, sending: true });
      try {
        const forced = demo.takeForcedError();
        if (forced) throw forced;
        const { draft } = attempt;
        const outcome = await createTransfer(
          {
            source_account_id: draft.sourceAccountId,
            destination_account_id: draft.destinationAccountId,
            amount: draft.amount,
            description: draft.description.trim() === "" ? null : draft.description.trim(),
          },
          attempt.key,
          demo.location(),
        );
        setState({
          attempt,
          transfer: outcome.transfer,
          replays: previous.replays + (outcome.replayed ? 1 : 0),
          error: null,
          sending: false,
        });
        await Promise.all([
          queryClient.invalidateQueries({ queryKey: ["accounts"] }),
          queryClient.invalidateQueries({ queryKey: ["transfers"] }),
        ]);
      } catch (caught) {
        const error = caught instanceof ApiError ? caught : networkError();
        setState({ ...previous, attempt, error, sending: false });
      } finally {
        inFlight.current = false;
      }
    },
    [queryClient],
  );

  const submit = useCallback(
    (draft: TransferDraft) => {
      void send(newAttempt(draft), IDLE);
    },
    [send],
  );

  const retry = useCallback(() => {
    if (state.attempt) void send(retryAttempt(state.attempt), state);
  }, [send, state]);

  const reset = useCallback(() => {
    setState(IDLE);
  }, []);

  return { ...state, submit, retry, reset };
}
