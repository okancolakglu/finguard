import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";

import { getAccount, setAccountStatus, type Account } from "@/api/endpoints";
import { ApiError } from "@/api/errors";
import { AccountStatusBadge } from "@/design/Badge";
import { Button } from "@/design/Button";
import { Card } from "@/design/Card";
import { ErrorAlert } from "@/design/ErrorAlert";
import { Field } from "@/design/Field";
import { MoneyText } from "@/design/MoneyText";
import { shortId } from "@/lib/format";

import { UUID_PATTERN } from "./ids";

/**
 * The API has no "list every account" endpoint, so accounts are looked up by id; the
 * ones looked up in this session stay listed for freezing and unfreezing.
 */
export function AccountLookup() {
  const queryClient = useQueryClient();
  const [id, setId] = useState("");
  const [accounts, setAccounts] = useState<Account[]>([]);

  function remember(account: Account) {
    setAccounts((current) =>
      [account, ...current.filter((item) => item.id !== account.id)].slice(0, 8),
    );
  }

  const lookup = useMutation({
    mutationFn: (accountId: string) => getAccount(accountId),
    onSuccess: remember,
  });
  const toggle = useMutation({
    mutationFn: (account: Account) =>
      setAccountStatus(account.id, account.status === "FROZEN" ? "ACTIVE" : "FROZEN"),
    onSuccess: async (account) => {
      remember(account);
      await queryClient.invalidateQueries({ queryKey: ["accounts"] });
    },
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    if (UUID_PATTERN.test(id.trim())) lookup.mutate(id.trim());
  }

  return (
    <Card title="Accounts">
      <form className="flex items-end gap-2" onSubmit={submit}>
        <div className="flex-1">
          <Field
            label="Look up an account"
            mono
            placeholder="account UUID"
            value={id}
            onChange={(event) => {
              setId(event.target.value);
            }}
            spellCheck={false}
          />
        </div>
        <Button type="submit" disabled={!UUID_PATTERN.test(id.trim()) || lookup.isPending}>
          Look up
        </Button>
      </form>
      {lookup.error instanceof ApiError && (
        <div className="mt-3">
          <ErrorAlert error={lookup.error} />
        </div>
      )}
      {toggle.error instanceof ApiError && (
        <div className="mt-3">
          <ErrorAlert error={toggle.error} />
        </div>
      )}
      <ul className="mt-3 divide-y divide-line" aria-live="polite">
        {accounts.map((account) => (
          <li key={account.id} className="flex flex-wrap items-center justify-between gap-2 py-3">
            <div>
              <p className="font-mono text-small">
                {shortId(account.id)} · {account.currency}
              </p>
              <p className="text-small text-muted">
                Balance <MoneyText value={account.balance} /> · owner {shortId(account.owner_id)}
              </p>
            </div>
            <div className="flex items-center gap-2">
              <AccountStatusBadge status={account.status} />
              {account.status !== "CLOSED" && (
                <Button
                  size="sm"
                  disabled={toggle.isPending}
                  onClick={() => {
                    toggle.mutate(account);
                  }}
                >
                  {account.status === "FROZEN" ? "Unfreeze" : "Freeze"}
                </Button>
              )}
            </div>
          </li>
        ))}
      </ul>
    </Card>
  );
}
