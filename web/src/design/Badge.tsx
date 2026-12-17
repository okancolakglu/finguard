import type { AccountStatus, ReviewStatus, TransferStatus } from "@/api/endpoints";

import { cx } from "./cx";

export type Tone = "ok" | "hold" | "bad" | "gone" | "frozen" | "neutral";

const TONE: Record<Tone, string> = {
  ok: "bg-ok-bg text-ok-fg",
  hold: "bg-hold-bg text-hold-fg",
  bad: "bg-bad-bg text-bad-fg",
  gone: "bg-gone-bg text-gone-fg",
  frozen: "bg-frozen-bg text-frozen-fg",
  neutral: "bg-surface2 text-muted",
};

/** A status is never colour alone: every badge pairs a glyph with a word. */
export function Badge({
  tone,
  glyph,
  children,
  className,
}: {
  tone: Tone;
  glyph: string;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <span
      className={cx(
        "inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-0.5 text-small font-semibold",
        TONE[tone],
        className,
      )}
    >
      <span aria-hidden="true" className="font-mono">
        {glyph}
      </span>
      {children}
    </span>
  );
}

// Customers see "Under review", never scores or rules.
const TRANSFER: Record<TransferStatus, [Tone, string, string]> = {
  COMPLETED: ["ok", "✓", "Completed"],
  FLAGGED: ["hold", "!", "Under review"],
  REJECTED: ["bad", "✕", "Rejected"],
  FAILED: ["bad", "✕", "Failed"],
  PENDING: ["gone", "…", "Pending"],
};

export function TransferStatusBadge({ status }: { status: TransferStatus }) {
  const [tone, glyph, label] = TRANSFER[status];
  return (
    <Badge tone={tone} glyph={glyph}>
      {label}
    </Badge>
  );
}

const ACCOUNT: Record<AccountStatus, [Tone, string, string]> = {
  ACTIVE: ["ok", "●", "Active"],
  FROZEN: ["frozen", "■", "Frozen"],
  CLOSED: ["gone", "–", "Closed"],
};

export function AccountStatusBadge({ status }: { status: AccountStatus }) {
  const [tone, glyph, label] = ACCOUNT[status];
  return (
    <Badge tone={tone} glyph={glyph}>
      {label}
    </Badge>
  );
}

const REVIEW: Record<ReviewStatus, [Tone, string, string]> = {
  OPEN: ["hold", "!", "Open"],
  CONFIRMED: ["bad", "✕", "Confirmed fraud"],
  DISMISSED: ["ok", "✓", "Dismissed"],
  EXPIRED: ["gone", "–", "Expired"],
};

export function ReviewStatusBadge({ status }: { status: ReviewStatus }) {
  const [tone, glyph, label] = REVIEW[status];
  return (
    <Badge tone={tone} glyph={glyph}>
      {label}
    </Badge>
  );
}

// Display bands use the default thresholds (40 flag, 80 reject). The engine's decision on
// the transaction is authoritative and shown beside the score where it is known.
export function scoreTone(score: number): Tone {
  if (score >= 80) return "bad";
  if (score >= 40) return "hold";
  return "ok";
}

export function ScoreBadge({ score }: { score: number }) {
  const tone = scoreTone(score);
  const glyph = tone === "bad" ? "✕" : tone === "hold" ? "!" : "✓";
  return (
    <Badge tone={tone} glyph={glyph} className="font-mono tabular">
      <span className="sr-only">Score </span>
      {score}
    </Badge>
  );
}
