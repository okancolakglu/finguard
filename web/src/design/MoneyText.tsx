import { formatMoney } from "@/lib/money";

import { cx } from "./cx";

/** Money is a decimal string with 4 decimals; it is never parsed to a float for display. */
export function MoneyText({
  value,
  currency,
  sign,
  className,
}: {
  value: string;
  currency?: string;
  sign?: "+" | "−";
  className?: string;
}) {
  return (
    <span className={cx("font-mono tabular whitespace-nowrap", className)}>
      {sign}
      {formatMoney(value)}
      {currency !== undefined && (
        <span className="ml-1.5 text-[0.55em] text-muted">{currency}</span>
      )}
    </span>
  );
}
