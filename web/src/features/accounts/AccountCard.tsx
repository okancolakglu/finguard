import { Link } from "react-router-dom";

import type { Account } from "@/api/endpoints";
import { AccountStatusBadge, Badge } from "@/design/Badge";
import { CopyId } from "@/design/CopyId";
import { MoneyText } from "@/design/MoneyText";
import { isZero } from "@/lib/money";
import { shortId } from "@/lib/format";

export function AccountCard({ account, linked = true }: { account: Account; linked?: boolean }) {
  const title = `${account.currency} account`;
  return (
    <article className="rounded-card border border-line bg-surface p-5 shadow-card">
      <div className="flex items-center justify-between gap-3">
        <h2 className="text-heading">
          {linked ? (
            <Link to={`/accounts/${account.id}`} className="hover:underline">
              {title}
            </Link>
          ) : (
            title
          )}
        </h2>
        <AccountStatusBadge status={account.status} />
      </div>
      <p className="mt-3 text-muted">Available</p>
      <p className="text-money">
        <MoneyText value={account.available_balance} currency={account.currency} />
      </p>
      <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-muted">
        <span>
          Balance <MoneyText value={account.balance} className="text-ink" />
        </span>
        {!isZero(account.held_amount) && (
          <Badge tone="hold" glyph="!">
            Held <MoneyText value={account.held_amount} />
          </Badge>
        )}
      </div>
      <div className="mt-3 border-t border-line pt-3 text-small text-muted">
        <span className="mr-2">Account ID (to receive money)</span>
        <CopyId value={account.id} label="account ID" display={shortId(account.id)} />
      </div>
    </article>
  );
}
