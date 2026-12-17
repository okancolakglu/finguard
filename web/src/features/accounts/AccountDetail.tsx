import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";

import { getAccount, getLedger } from "@/api/endpoints";
import { ApiError } from "@/api/errors";
import { queryKeys } from "@/api/queryKeys";
import { Card } from "@/design/Card";
import { ErrorAlert } from "@/design/ErrorAlert";
import { EmptyState, LoadMore, PageHeader, Skeleton } from "@/design/misc";
import { MoneyText } from "@/design/MoneyText";
import { formatDateTime, shortId } from "@/lib/format";

import { AccountCard } from "./AccountCard";

export function AccountDetail() {
  const { accountId = "" } = useParams();
  const account = useQuery({
    queryKey: queryKeys.account(accountId),
    queryFn: ({ signal }) => getAccount(accountId, signal),
  });
  const ledger = useInfiniteQuery({
    queryKey: queryKeys.ledger(accountId),
    queryFn: ({ pageParam, signal }) => getLedger(accountId, pageParam, signal),
    initialPageParam: null as string | null,
    getNextPageParam: (page) => page.next_cursor,
  });
  const entries = ledger.data?.pages.flatMap((page) => page.items) ?? [];

  return (
    <div className="mx-auto max-w-4xl">
      <Link to="/home" className="text-accent hover:underline">
        ← Home
      </Link>
      <div className="mt-3">
        <PageHeader
          title={account.data ? `${account.data.currency} account` : "Account"}
          subtitle="Every movement is a ledger entry; the balance is their running sum."
        />
      </div>
      {account.isPending && <Skeleton label="Loading account" />}
      {account.error instanceof ApiError && <ErrorAlert error={account.error} />}
      {account.data && <AccountCard account={account.data} linked={false} />}

      <Card className="mt-6" title="Ledger">
        {ledger.isPending && <Skeleton label="Loading ledger" />}
        {ledger.error instanceof ApiError && <ErrorAlert error={ledger.error} />}
        {ledger.data && entries.length === 0 && (
          <EmptyState title="No entries yet">Deposits and transfers appear here.</EmptyState>
        )}
        {entries.length > 0 && (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[560px] text-left">
              <caption className="sr-only">Ledger entries, newest first</caption>
              <thead className="text-small text-muted">
                <tr className="border-b border-line">
                  <th scope="col" className="py-2 pr-3 font-semibold">
                    #
                  </th>
                  <th scope="col" className="py-2 pr-3 font-semibold">
                    When
                  </th>
                  <th scope="col" className="py-2 pr-3 font-semibold">
                    Transaction
                  </th>
                  <th scope="col" className="py-2 pr-3 text-right font-semibold">
                    Amount
                  </th>
                  <th scope="col" className="py-2 text-right font-semibold">
                    Balance after
                  </th>
                </tr>
              </thead>
              <tbody>
                {entries.map((entry) => (
                  <tr key={entry.id} className="border-b border-line last:border-0">
                    <td className="py-3 pr-3 font-mono text-small text-muted">{entry.entry_seq}</td>
                    <td className="py-3 pr-3">{formatDateTime(entry.created_at)}</td>
                    <td className="py-3 pr-3 font-mono text-small">
                      {shortId(entry.transaction_id)}
                    </td>
                    <td className="py-3 pr-3 text-right">
                      <span className="sr-only">
                        {entry.direction === "CREDIT" ? "Credit" : "Debit"}{" "}
                      </span>
                      <MoneyText
                        value={entry.amount}
                        sign={entry.direction === "CREDIT" ? "+" : "−"}
                      />
                    </td>
                    <td className="py-3 text-right">
                      <MoneyText value={entry.balance_after} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {ledger.data && (
          <LoadMore
            shown={entries.length}
            hasMore={ledger.hasNextPage}
            loading={ledger.isFetchingNextPage}
            onLoad={() => void ledger.fetchNextPage()}
          />
        )}
      </Card>
    </div>
  );
}
