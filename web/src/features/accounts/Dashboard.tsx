import { useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";

import { listAccounts, listTransfers } from "@/api/endpoints";
import { ApiError } from "@/api/errors";
import { queryKeys } from "@/api/queryKeys";
import { Button } from "@/design/Button";
import { Card } from "@/design/Card";
import { ErrorAlert } from "@/design/ErrorAlert";
import { Field } from "@/design/Field";
import { EmptyState, PageHeader, Skeleton } from "@/design/misc";
import { useUser } from "@/features/auth/AuthProvider";
import { TransferRow } from "@/features/transfers/TransferRow";
import { displayName, greeting } from "@/lib/format";

import { AccountCard } from "./AccountCard";
import { OpenAccountDialog } from "./OpenAccountDialog";

export function Dashboard() {
  const user = useUser();
  const [opening, setOpening] = useState(false);
  const accounts = useQuery({
    queryKey: queryKeys.accounts,
    queryFn: ({ signal }) => listAccounts(signal),
  });
  const recent = useQuery({
    queryKey: queryKeys.recentTransfers,
    queryFn: ({ signal }) => listTransfers(null, null, 5, signal),
  });

  return (
    <div className="mx-auto max-w-4xl">
      <PageHeader
        title={`${greeting()}, ${displayName(user.email)}`}
        subtitle="Balances are the ledger’s cached view. Held funds cannot be spent."
        actions={
          <Button
            onClick={() => {
              setOpening(true);
            }}
          >
            Open account
          </Button>
        }
      />

      {accounts.isPending && <Skeleton label="Loading accounts" />}
      {accounts.error instanceof ApiError && <ErrorAlert error={accounts.error} />}
      {accounts.data?.length === 0 && (
        <Card>
          <EmptyState
            title="No accounts yet"
            action={
              <Button
                variant="primary"
                onClick={() => {
                  setOpening(true);
                }}
              >
                Open your first account
              </Button>
            }
          >
            Open an account in a currency to receive and send money.
          </EmptyState>
        </Card>
      )}
      <div className="grid gap-4 md:grid-cols-2">
        {accounts.data?.map((account) => (
          <AccountCard key={account.id} account={account} />
        ))}
      </div>

      <Card
        className="mt-6"
        title="Recent activity"
        actions={
          <Link to="/transfers" className="font-medium text-accent hover:underline">
            See all
          </Link>
        }
      >
        {recent.isPending && <Skeleton label="Loading transfers" />}
        {recent.error instanceof ApiError && <ErrorAlert error={recent.error} />}
        {recent.data?.items.length === 0 && (
          <EmptyState
            title="No transfers yet"
            action={
              <Link to="/send" className="font-medium text-accent hover:underline">
                New transfer
              </Link>
            }
          >
            Transfers you send appear here.
          </EmptyState>
        )}
        <ul className="divide-y divide-line">
          {recent.data?.items.map((transfer) => (
            <li key={transfer.id}>
              <TransferRow transfer={transfer} />
            </li>
          ))}
        </ul>
      </Card>

      {accounts.data !== undefined && accounts.data.length > 0 && <QuickTransfer />}

      <OpenAccountDialog
        open={opening}
        onClose={() => {
          setOpening(false);
        }}
        existing={accounts.data?.map((account) => account.currency) ?? []}
      />
    </div>
  );
}

function QuickTransfer() {
  const navigate = useNavigate();
  const [to, setTo] = useState("");

  function submit(event: FormEvent) {
    event.preventDefault();
    void navigate(`/send?to=${encodeURIComponent(to.trim())}`);
  }

  return (
    <Card className="mt-6" title="Quick transfer">
      <form onSubmit={submit} className="flex flex-col gap-4">
        <Field
          label="Recipient account ID"
          placeholder="UUID of the recipient"
          mono
          value={to}
          onChange={(event) => {
            setTo(event.target.value);
          }}
        />
        <Button type="submit" variant="primary" size="lg" disabled={to.trim() === ""}>
          Continue
        </Button>
      </form>
    </Card>
  );
}
