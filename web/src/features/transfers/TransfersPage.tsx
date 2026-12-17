import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";

import { getTransfer, listTransfers, type TransferStatus } from "@/api/endpoints";
import { ApiError } from "@/api/errors";
import { queryKeys } from "@/api/queryKeys";
import { TransferStatusBadge } from "@/design/Badge";
import { Card } from "@/design/Card";
import { CopyId } from "@/design/CopyId";
import { Dialog } from "@/design/Dialog";
import { ErrorAlert } from "@/design/ErrorAlert";
import { Chip, EmptyState, KeyValue, LoadMore, PageHeader, Skeleton } from "@/design/misc";
import { MoneyText } from "@/design/MoneyText";
import { formatDateTime } from "@/lib/format";

import { TransferRow } from "./TransferRow";

const FILTERS: [TransferStatus | null, string][] = [
  [null, "All"],
  ["COMPLETED", "Completed"],
  ["FLAGGED", "Under review"],
  ["REJECTED", "Rejected"],
];

export function TransfersPage() {
  const [status, setStatus] = useState<TransferStatus | null>(null);
  const [openId, setOpenId] = useState<string | null>(null);
  const pages = useInfiniteQuery({
    queryKey: queryKeys.transfers(status),
    queryFn: ({ pageParam, signal }) => listTransfers(status, pageParam, undefined, signal),
    initialPageParam: null as string | null,
    getNextPageParam: (page) => page.next_cursor,
  });
  const transfers = pages.data?.pages.flatMap((page) => page.items) ?? [];

  return (
    <div className="mx-auto max-w-4xl">
      <PageHeader
        title="Transfers"
        subtitle="Transfers you sent, newest first. Money you receive shows in each account’s ledger."
        actions={
          <Link
            to="/send"
            className="inline-flex h-10 items-center rounded-field bg-accent px-4 font-medium text-on-accent"
          >
            New transfer
          </Link>
        }
      />
      <div className="mb-4 flex flex-wrap gap-2" role="group" aria-label="Filter by status">
        {FILTERS.map(([value, label]) => (
          <Chip
            key={label}
            pressed={status === value}
            onClick={() => {
              setStatus(value);
            }}
          >
            {label}
          </Chip>
        ))}
      </div>
      <Card>
        {pages.isPending && <Skeleton label="Loading transfers" />}
        {pages.error instanceof ApiError && <ErrorAlert error={pages.error} />}
        {pages.data && transfers.length === 0 && (
          <EmptyState title="No transfers here">Nothing matches this filter yet.</EmptyState>
        )}
        <ul className="divide-y divide-line">
          {transfers.map((transfer) => (
            <li key={transfer.id}>
              <TransferRow
                transfer={transfer}
                onOpen={() => {
                  setOpenId(transfer.id);
                }}
              />
            </li>
          ))}
        </ul>
        {pages.data && (
          <LoadMore
            shown={transfers.length}
            hasMore={pages.hasNextPage}
            loading={pages.isFetchingNextPage}
            onLoad={() => void pages.fetchNextPage()}
          />
        )}
      </Card>
      <TransferDrawer
        id={openId}
        onClose={() => {
          setOpenId(null);
        }}
      />
    </div>
  );
}

function TransferDrawer({ id, onClose }: { id: string | null; onClose: () => void }) {
  const transfer = useQuery({
    queryKey: queryKeys.transfer(id ?? ""),
    queryFn: ({ signal }) => getTransfer(id ?? "", signal),
    enabled: id !== null,
  });
  const data = transfer.data;
  return (
    <Dialog open={id !== null} onClose={onClose} title="Transfer" variant="drawer">
      {transfer.isPending && <Skeleton />}
      {transfer.error instanceof ApiError && <ErrorAlert error={transfer.error} />}
      {data && (
        <dl className="flex flex-col gap-4">
          <KeyValue label="Status">
            <TransferStatusBadge status={data.status} />
            {data.status === "FLAGGED" && (
              <p className="mt-2 text-small text-muted">
                The amount is held until a reviewer decides. It cannot be spent meanwhile.
              </p>
            )}
          </KeyValue>
          <KeyValue label="Amount">
            <MoneyText value={data.amount} currency={data.currency} className="text-[20px]" />
          </KeyValue>
          <KeyValue label="From">
            <CopyId value={data.source_account_id} label="source account ID" />
          </KeyValue>
          <KeyValue label="To">
            <CopyId value={data.destination_account_id} label="destination account ID" />
          </KeyValue>
          <KeyValue label="Description">{data.description ?? "—"}</KeyValue>
          <KeyValue label="Created">{formatDateTime(data.created_at)}</KeyValue>
          <KeyValue label="Completed">
            {data.completed_at ? formatDateTime(data.completed_at) : "—"}
          </KeyValue>
          <KeyValue label="Transfer ID">
            <CopyId value={data.id} label="transfer ID" />
          </KeyValue>
        </dl>
      )}
    </Dialog>
  );
}
