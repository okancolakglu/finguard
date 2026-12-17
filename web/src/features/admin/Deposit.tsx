import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";

import { deposit } from "@/api/endpoints";
import { ApiError } from "@/api/errors";
import { Alert } from "@/design/Alert";
import { Button } from "@/design/Button";
import { Card } from "@/design/Card";
import { ErrorAlert } from "@/design/ErrorAlert";
import { Field } from "@/design/Field";
import { MoneyText } from "@/design/MoneyText";
import { AMOUNT_PROBLEM_TEXT, checkAmount } from "@/lib/money";
import { shortId } from "@/lib/format";

import { UUID_PATTERN } from "./ids";

export function Deposit() {
  const queryClient = useQueryClient();
  const [accountId, setAccountId] = useState("");
  const [amount, setAmount] = useState("");
  const [reference, setReference] = useState("");
  const [touched, setTouched] = useState(false);
  const amountCheck = checkAmount(amount);
  const idError = UUID_PATTERN.test(accountId.trim())
    ? null
    : "Enter the destination account UUID.";
  const amountError = amountCheck.ok ? null : AMOUNT_PROBLEM_TEXT[amountCheck.problem];

  const mutation = useMutation({
    mutationFn: () => deposit(accountId.trim(), amount.trim(), reference.trim() || null),
    onSuccess: async () => {
      setAmount("");
      setReference("");
      setTouched(false);
      await queryClient.invalidateQueries({ queryKey: ["accounts"] });
    },
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    setTouched(true);
    if (idError === null && amountError === null) mutation.mutate();
  }

  const result = mutation.data;
  return (
    <Card title="Deposit (simulated top-up from treasury)">
      <form className="flex flex-col gap-4" onSubmit={submit} noValidate>
        <Field
          label="Account ID"
          mono
          placeholder="destination account UUID"
          value={accountId}
          onChange={(event) => {
            setAccountId(event.target.value);
          }}
          error={touched ? idError : null}
          spellCheck={false}
        />
        <Field
          label="Amount"
          mono
          inputMode="decimal"
          placeholder="1000.00"
          value={amount}
          onChange={(event) => {
            setAmount(event.target.value);
          }}
          error={touched ? amountError : null}
        />
        <Field
          label="Reference"
          placeholder="Opening balance"
          maxLength={140}
          value={reference}
          onChange={(event) => {
            setReference(event.target.value);
          }}
        />
        {mutation.error instanceof ApiError && <ErrorAlert error={mutation.error} />}
        <div aria-live="polite">
          {result && (
            <Alert tone="ok" title="Deposit booked">
              {shortId(result.account.id)} balance is now{" "}
              <MoneyText value={result.account.balance} currency={result.account.currency} />.
            </Alert>
          )}
        </div>
        <Button type="submit" variant="primary" size="lg" disabled={mutation.isPending}>
          {mutation.isPending ? "Depositing…" : "Deposit"}
        </Button>
      </form>
    </Card>
  );
}
