import type { ReactNode } from "react";

import { cx } from "./cx";

type AlertTone = "ok" | "hold" | "bad" | "frozen" | "info";

const TONE: Record<AlertTone, string> = {
  ok: "border-ok-fg bg-ok-bg",
  hold: "border-hold-fg bg-hold-bg",
  bad: "border-bad-fg bg-bad-bg",
  frozen: "border-frozen-fg bg-frozen-bg",
  info: "border-line bg-surface2",
};

const ICON_TONE: Record<AlertTone, string> = {
  ok: "border-ok-fg text-ok-fg",
  hold: "border-hold-fg text-hold-fg",
  bad: "border-bad-fg text-bad-fg",
  frozen: "border-frozen-fg text-frozen-fg",
  info: "border-muted text-muted",
};

const GLYPH: Record<AlertTone, string> = { ok: "✓", hold: "!", bad: "!", frozen: "■", info: "i" };

export function Alert({
  tone,
  title,
  children,
  large = false,
  className,
}: {
  tone: AlertTone;
  title: ReactNode;
  children?: ReactNode;
  large?: boolean;
  className?: string;
}) {
  return (
    <div className={cx("flex gap-4 rounded-alert border p-4 text-ink", TONE[tone], className)}>
      <span
        aria-hidden="true"
        className={cx(
          "flex shrink-0 items-center justify-center rounded-full border-2 font-semibold",
          large ? "h-14 w-14 text-2xl" : "h-7 w-7 text-sm",
          ICON_TONE[tone],
        )}
      >
        {GLYPH[tone]}
      </span>
      <div className="min-w-0 flex-1">
        <p className={cx("font-semibold", large ? "text-title" : "text-heading")}>{title}</p>
        {children !== undefined && <div className="mt-1 text-muted">{children}</div>}
      </div>
    </div>
  );
}
