import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { CURRENCIES, openAccount, type Currency } from "@/api/endpoints";
import { ApiError } from "@/api/errors";
import { queryKeys } from "@/api/queryKeys";
import { Button } from "@/design/Button";
import { Dialog } from "@/design/Dialog";
import { ErrorAlert } from "@/design/ErrorAlert";
import { Select } from "@/design/Field";
import { useToast } from "@/design/Toast";

export function OpenAccountDialog({
  open,
  onClose,
  existing,
}: {
  open: boolean;
  onClose: () => void;
  existing: readonly Currency[];
}) {
  const available = CURRENCIES.filter((currency) => !existing.includes(currency));
  const [currency, setCurrency] = useState<Currency | "">("");
  const queryClient = useQueryClient();
  const toast = useToast();
  const chosen = currency !== "" && available.includes(currency) ? currency : available[0];

  const mutation = useMutation({
    mutationFn: (value: Currency) => openAccount(value),
    onSuccess: async (account) => {
      await queryClient.invalidateQueries({ queryKey: queryKeys.accounts });
      toast(`${account.currency} account opened`);
      onClose();
    },
  });

  return (
    <Dialog open={open} onClose={onClose} title="Open account">
      {chosen === undefined ? (
        <p>You already have an account in every supported currency.</p>
      ) : (
        <form
          className="flex flex-col gap-4"
          onSubmit={(event) => {
            event.preventDefault();
            mutation.mutate(chosen);
          }}
        >
          <p className="text-muted">One account per currency. Transfers stay in one currency.</p>
          <Select
            label="Currency"
            value={chosen}
            onChange={(event) => {
              setCurrency(event.target.value as Currency);
            }}
          >
            {available.map((value) => (
              <option key={value} value={value}>
                {value}
              </option>
            ))}
          </Select>
          {mutation.error instanceof ApiError && <ErrorAlert error={mutation.error} />}
          <div className="flex justify-end gap-2">
            <Button onClick={onClose}>Cancel</Button>
            <Button type="submit" variant="primary" disabled={mutation.isPending}>
              {mutation.isPending ? "Opening…" : "Open account"}
            </Button>
          </div>
        </form>
      )}
    </Dialog>
  );
}
