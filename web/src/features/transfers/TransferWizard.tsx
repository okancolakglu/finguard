import { useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";

import { listAccounts, listTransfers, type Account } from "@/api/endpoints";
import { describeError, isSafeToRetry } from "@/api/errors";
import { queryKeys } from "@/api/queryKeys";
import { Alert } from "@/design/Alert";
import { Button } from "@/design/Button";
import { Card } from "@/design/Card";
import { cx } from "@/design/cx";
import { ErrorAlert } from "@/design/ErrorAlert";
import { Field } from "@/design/Field";
import { EmptyState, KeyValue, PageHeader, Skeleton, Stepper } from "@/design/misc";
import { MoneyText } from "@/design/MoneyText";
import { relativeTime, shortId } from "@/lib/format";
import { AMOUNT_PROBLEM_TEXT, checkAmount, exceeds, formatMoney } from "@/lib/money";
import { useRetryCountdown } from "@/lib/useCountdown";

import { IdempotencyPanel } from "./IdempotencyPanel";
import { useTransferSubmission } from "./useTransferSubmission";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const STEPS = ["Recipient", "Amount", "Review"];

export function TransferWizard() {
  const [params] = useSearchParams();
  const accounts = useQuery({
    queryKey: queryKeys.accounts,
    queryFn: ({ signal }) => listAccounts(signal),
  });
  const [step, setStep] = useState(0);
  const [sourceId, setSourceId] = useState<string | null>(null);
  const [recipient, setRecipient] = useState(params.get("to") ?? "");
  const [amount, setAmount] = useState("");
  const [description, setDescription] = useState("");
  const submission = useTransferSubmission();

  const active = accounts.data?.filter((account) => account.status === "ACTIVE") ?? [];
  const source = active.find((account) => account.id === sourceId) ?? active[0];
  const finished = submission.attempt !== null;

  function edit() {
    submission.reset();
    setStep(1);
  }

  function startOver() {
    submission.reset();
    setRecipient("");
    setAmount("");
    setDescription("");
    setStep(0);
  }

  if (accounts.isPending) return <Skeleton label="Loading accounts" />;
  if (!source) {
    return (
      <div className="mx-auto max-w-xl">
        <PageHeader title="New transfer" />
        <Card>
          <EmptyState title="No active account">
            Open an account and receive money before sending a transfer.
          </EmptyState>
        </Card>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-xl">
      <PageHeader title="New transfer" />
      {finished ? (
        <TransferResult submission={submission} onEdit={edit} onNew={startOver} />
      ) : (
        <>
          <Stepper steps={STEPS} current={step} />
          {step === 0 && (
            <RecipientStep
              accounts={active}
              source={source}
              recipient={recipient}
              onSource={setSourceId}
              onRecipient={setRecipient}
              onNext={() => {
                setStep(1);
              }}
            />
          )}
          {step === 1 && (
            <AmountStep
              source={source}
              amount={amount}
              description={description}
              onAmount={setAmount}
              onDescription={setDescription}
              onBack={() => {
                setStep(0);
              }}
              onNext={() => {
                setStep(2);
              }}
            />
          )}
          {step === 2 && (
            <Card title="Review">
              <dl className="grid gap-4 sm:grid-cols-2">
                <KeyValue label="From">
                  {source.currency} account{" "}
                  <span className="font-mono text-small">{shortId(source.id)}</span>
                </KeyValue>
                <KeyValue label="To">
                  <span className="font-mono text-small">{shortId(recipient.trim())}</span>
                </KeyValue>
                <KeyValue label="Amount">
                  <MoneyText
                    value={amount.trim()}
                    currency={source.currency}
                    className="text-[20px]"
                  />
                </KeyValue>
                <KeyValue label="Description">{description.trim() || "—"}</KeyValue>
              </dl>
              <p className="mt-4 text-small text-muted">
                Sending creates a new Idempotency-Key for this attempt.
              </p>
              <div className="mt-5 flex gap-2">
                <Button
                  onClick={() => {
                    setStep(1);
                  }}
                >
                  Back
                </Button>
                <Button
                  variant="primary"
                  className="flex-1"
                  disabled={submission.sending}
                  onClick={() => {
                    submission.submit({
                      sourceAccountId: source.id,
                      destinationAccountId: recipient.trim(),
                      amount: amount.trim(),
                      description,
                    });
                  }}
                >
                  Send <MoneyText value={amount.trim()} currency={source.currency} />
                </Button>
              </div>
            </Card>
          )}
        </>
      )}
    </div>
  );
}

function RecipientStep({
  accounts,
  source,
  recipient,
  onSource,
  onRecipient,
  onNext,
}: {
  accounts: Account[];
  source: Account;
  recipient: string;
  onSource: (id: string) => void;
  onRecipient: (value: string) => void;
  onNext: () => void;
}) {
  const [touched, setTouched] = useState(false);
  const value = recipient.trim();
  const error = !UUID.test(value)
    ? "Enter the recipient’s account ID (a UUID)."
    : value.toLowerCase() === source.id
      ? "Choose an account other than the source."
      : null;

  function submit(event: FormEvent) {
    event.preventDefault();
    setTouched(true);
    if (error === null) onNext();
  }

  return (
    <>
      <Card>
        <form onSubmit={submit} className="flex flex-col gap-5" noValidate>
          <fieldset className="flex flex-col gap-2">
            <legend className="mb-2 font-semibold">From</legend>
            {accounts.map((account) => (
              <label
                key={account.id}
                className={cx(
                  "flex cursor-pointer items-center gap-3 rounded-field border p-3",
                  account.id === source.id ? "border-accent ring-1 ring-accent" : "border-line",
                )}
              >
                <input
                  type="radio"
                  name="source"
                  className="sr-only"
                  checked={account.id === source.id}
                  onChange={() => {
                    onSource(account.id);
                  }}
                />
                <span className="rounded-full bg-surface2 px-2.5 py-0.5 font-mono font-semibold">
                  {account.currency}
                </span>
                <span className="text-muted">
                  Available <MoneyText value={account.available_balance} className="text-ink" />
                </span>
              </label>
            ))}
          </fieldset>
          <Field
            label="Recipient account ID"
            placeholder="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
            mono
            value={recipient}
            onChange={(event) => {
              onRecipient(event.target.value);
            }}
            onBlur={() => {
              setTouched(true);
            }}
            hint="Recipients are addressed by account UUID, in the same currency."
            error={touched ? error : null}
            autoComplete="off"
            spellCheck={false}
          />
          <Button type="submit" variant="primary" size="lg">
            Continue
          </Button>
        </form>
      </Card>
      <SavedRecipients currency={source.currency} onPick={onRecipient} />
    </>
  );
}

/** Recipients come from your own transfer history: the API addresses accounts by id only. */
function SavedRecipients({ currency, onPick }: { currency: string; onPick: (id: string) => void }) {
  const history = useQuery({
    queryKey: ["transfers", "history-recipients"],
    queryFn: ({ signal }) => listTransfers("COMPLETED", null, 50, signal),
  });
  const recipients = useMemo(() => {
    const seen = new Map<string, string>();
    for (const transfer of history.data?.items ?? []) {
      if (transfer.currency === currency && !seen.has(transfer.destination_account_id)) {
        seen.set(transfer.destination_account_id, transfer.created_at);
      }
    }
    return [...seen.entries()].slice(0, 5);
  }, [history.data, currency]);

  if (recipients.length === 0) return null;
  return (
    <Card className="mt-4" title="Recent recipients">
      <ul className="flex flex-col gap-2">
        {recipients.map(([id, lastPaid]) => (
          <li key={id}>
            <button
              type="button"
              onClick={() => {
                onPick(id);
              }}
              className="w-full rounded-field border border-line p-3 text-left hover:bg-surface2"
            >
              <span className="font-mono">{shortId(id)}</span>
              <span className="ml-2 rounded-full bg-surface2 px-2 py-0.5 text-small font-semibold">
                {currency}
              </span>
              <span className="block text-small text-muted">
                Last paid {relativeTime(lastPaid)}
              </span>
            </button>
          </li>
        ))}
      </ul>
    </Card>
  );
}

function AmountStep({
  source,
  amount,
  description,
  onAmount,
  onDescription,
  onBack,
  onNext,
}: {
  source: Account;
  amount: string;
  description: string;
  onAmount: (value: string) => void;
  onDescription: (value: string) => void;
  onBack: () => void;
  onNext: () => void;
}) {
  const [touched, setTouched] = useState(false);
  const check = checkAmount(amount);
  const error = !check.ok
    ? AMOUNT_PROBLEM_TEXT[check.problem]
    : exceeds(check.value, source.available_balance)
      ? `More than the available ${formatMoney(source.available_balance)} ${source.currency}. Held funds cannot be spent.`
      : null;

  function submit(event: FormEvent) {
    event.preventDefault();
    setTouched(true);
    if (error === null) onNext();
  }

  return (
    <Card>
      <form onSubmit={submit} className="flex flex-col gap-5" noValidate>
        <Field
          label={`Amount (${source.currency})`}
          inputMode="decimal"
          placeholder="0.00"
          mono
          value={amount}
          onChange={(event) => {
            onAmount(event.target.value);
          }}
          onBlur={() => {
            setTouched(true);
          }}
          hint={`Available ${formatMoney(source.available_balance)} ${source.currency}`}
          error={touched ? error : null}
          autoComplete="off"
        />
        <Field
          label="Description (optional)"
          maxLength={140}
          value={description}
          onChange={(event) => {
            onDescription(event.target.value);
          }}
          hint={`${description.length}/140`}
        />
        <div className="flex gap-2">
          <Button onClick={onBack}>Back</Button>
          <Button type="submit" variant="primary" className="flex-1">
            Continue
          </Button>
        </div>
      </form>
    </Card>
  );
}

function TransferResult({
  submission,
  onEdit,
  onNew,
}: {
  submission: ReturnType<typeof useTransferSubmission>;
  onEdit: () => void;
  onNew: () => void;
}) {
  const navigate = useNavigate();
  const { transfer, error, attempt, sending } = submission;
  const secondsLeft = useRetryCountdown(error);
  const heading = useRef<HTMLDivElement>(null);

  useEffect(() => {
    heading.current?.focus();
  }, [transfer?.status, error]);

  if (attempt === null) return null;
  const canRetry = error !== null && isSafeToRetry(error);

  return (
    <div className="flex flex-col gap-4">
      <div ref={heading} tabIndex={-1} aria-live="polite" className="outline-none">
        {sending && <Alert tone="info" title="Sending…" />}
        {!sending && error !== null && (
          <ErrorAlert error={error} secondsLeft={secondsLeft}>
            {describeError(error).action === "signin" && (
              <p className="mt-2">Sign in again; nothing was sent.</p>
            )}
          </ErrorAlert>
        )}
        {!sending && error === null && transfer !== null && <Outcome transfer={transfer} />}
      </div>
      <IdempotencyPanel
        idempotencyKey={attempt.key}
        replays={submission.replays}
        failed={error !== null}
        canRetry={canRetry}
        waitLabel={secondsLeft > 0 ? `Retry in ${secondsLeft} s` : ""}
        sending={sending}
        onRetry={submission.retry}
        onEdit={onEdit}
      />
      <div className="flex flex-wrap gap-2">
        <Button variant="primary" onClick={onNew}>
          New transfer
        </Button>
        <Button onClick={() => void navigate("/transfers")}>View transfers</Button>
      </div>
    </div>
  );
}

function Outcome({
  transfer,
}: {
  transfer: NonNullable<ReturnType<typeof useTransferSubmission>["transfer"]>;
}) {
  const money = `${formatMoney(transfer.amount)} ${transfer.currency}`;
  switch (transfer.status) {
    case "COMPLETED":
      return (
        <Alert tone="ok" large title="Transfer completed">
          {money} sent to {shortId(transfer.destination_account_id)}. Ledger entries written.
        </Alert>
      );
    case "FLAGGED":
      return (
        <Alert tone="hold" large title="Under review">
          Funds are held until a reviewer decides. {money} is reserved and cannot be spent
          elsewhere. If nobody decides within 24 hours, the hold is released.
        </Alert>
      );
    case "REJECTED":
      return (
        <Alert tone="bad" large title="Transfer rejected">
          The transfer was not accepted. Nothing moved.
        </Alert>
      );
    case "FAILED":
    case "PENDING":
      return (
        <Alert tone="bad" large title="Transfer not completed">
          Nothing moved. Check your transfers for its current status.
        </Alert>
      );
  }
}
