import Big from "big.js";

// Money is a decimal string end to end, as the API sends it ("1250.5000"). big.js is
// used for comparisons only; strict mode makes it throw if a number ever reaches it.
Big.strict = true;

/** The API's input rule: positive, at most 15 integer digits and 4 decimals. */
const MONEY_INPUT = /^\d{1,15}(\.\d{1,4})?$/;

export type AmountProblem = "empty" | "format" | "precision" | "zero";

export type AmountCheck = { ok: true; value: string } | { ok: false; problem: AmountProblem };

export function checkAmount(raw: string): AmountCheck {
  const value = raw.trim();
  if (value === "") return { ok: false, problem: "empty" };
  if (!MONEY_INPUT.test(value)) {
    return /^\d+\.\d{5,}$/.test(value)
      ? { ok: false, problem: "precision" }
      : { ok: false, problem: "format" };
  }
  if (new Big(value).eq("0")) return { ok: false, problem: "zero" };
  return { ok: true, value };
}

export const AMOUNT_PROBLEM_TEXT: Record<AmountProblem, string> = {
  empty: "Enter an amount.",
  format: "Use digits and an optional decimal point, for example 125.50.",
  precision: "At most 4 decimal places.",
  zero: "The amount must be greater than zero.",
};

/** "13850.5" -> "13,850.5000". Grouping and padding are done on the string itself. */
export function formatMoney(value: string): string {
  const negative = value.startsWith("-");
  const [integer = "0", fraction = ""] = (negative ? value.slice(1) : value).split(".");
  const grouped = integer.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return `${negative ? "-" : ""}${grouped}.${fraction.padEnd(4, "0").slice(0, 4)}`;
}

export function compareMoney(a: string, b: string): -1 | 0 | 1 {
  return new Big(a).cmp(new Big(b));
}

export function exceeds(amount: string, available: string): boolean {
  return compareMoney(amount, available) > 0;
}

export function isZero(value: string): boolean {
  return new Big(value).eq("0");
}
