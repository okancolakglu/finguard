import type { Transfer } from "@/api/endpoints";
import { TransferStatusBadge } from "@/design/Badge";
import { MoneyText } from "@/design/MoneyText";
import { formatDateTime, shortId } from "@/lib/format";

export function TransferRow({ transfer, onOpen }: { transfer: Transfer; onOpen?: () => void }) {
  const body = (
    <>
      <div className="min-w-0">
        <p className="truncate font-semibold">
          To <span className="font-mono">{shortId(transfer.destination_account_id)}</span>
        </p>
        <p className="truncate text-small text-muted">
          {formatDateTime(transfer.created_at)}
          {transfer.description ? ` · ${transfer.description}` : ""}
        </p>
      </div>
      <div className="flex shrink-0 flex-col items-end gap-1">
        <MoneyText
          value={transfer.amount}
          sign="−"
          currency={transfer.currency}
          className="font-medium"
        />
        <TransferStatusBadge status={transfer.status} />
      </div>
    </>
  );
  const className = "flex w-full items-center justify-between gap-4 py-3 text-left";
  return onOpen ? (
    <button type="button" onClick={onOpen} className={`${className} hover:bg-surface2`}>
      {body}
    </button>
  ) : (
    <div className={className}>{body}</div>
  );
}
