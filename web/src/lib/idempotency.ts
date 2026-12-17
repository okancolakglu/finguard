// One Idempotency-Key per submission attempt. "Retry" reuses the attempt (same key);
// editing the transfer discards it, so the next submission gets a new key.

export interface TransferDraft {
  sourceAccountId: string;
  destinationAccountId: string;
  amount: string;
  description: string;
}

export interface TransferAttempt {
  readonly key: string;
  readonly draft: TransferDraft;
  /** How many times this exact request has been sent. */
  readonly sends: number;
}

export function newAttempt(
  draft: TransferDraft,
  makeKey: () => string = () => crypto.randomUUID(),
): TransferAttempt {
  return { key: makeKey(), draft: { ...draft }, sends: 1 };
}

export function retryAttempt(attempt: TransferAttempt): TransferAttempt {
  return { ...attempt, sends: attempt.sends + 1 };
}
