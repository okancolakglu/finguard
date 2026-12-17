import type { ReactNode } from "react";

import { Button } from "./Button";
import { cx } from "./cx";

export function PageHeader({
  title,
  subtitle,
  actions,
}: {
  title: ReactNode;
  subtitle?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <div className="mb-6 flex flex-wrap items-start justify-between gap-4">
      <div>
        <h1 className="text-title">{title}</h1>
        {subtitle !== undefined && <p className="mt-1 text-muted">{subtitle}</p>}
      </div>
      {actions}
    </div>
  );
}

export function Skeleton({ lines = 3, label = "Loading" }: { lines?: number; label?: string }) {
  return (
    <div role="status" aria-label={label} className="flex flex-col gap-3">
      {Array.from({ length: lines }, (_, index) => (
        <div
          key={index}
          className="h-4 animate-pulse rounded bg-surface2"
          style={{ width: `${90 - index * 15}%` }}
        />
      ))}
    </div>
  );
}

export function EmptyState({
  title,
  children,
  action,
}: {
  title: string;
  children?: ReactNode;
  action?: ReactNode;
}) {
  return (
    <div className="flex flex-col items-center gap-2 py-8 text-center">
      <p className="text-heading">{title}</p>
      {children !== undefined && <p className="max-w-sm text-muted">{children}</p>}
      {action}
    </div>
  );
}

export function LoadMore({
  hasMore,
  loading,
  onLoad,
  shown,
}: {
  hasMore: boolean;
  loading: boolean;
  onLoad: () => void;
  shown: number;
}) {
  return (
    <div className="mt-4 flex items-center justify-between gap-3">
      <p className="text-small text-muted" aria-live="polite">
        Showing {shown}
        {hasMore ? "" : " (all)"}
      </p>
      {hasMore && (
        <Button onClick={onLoad} disabled={loading}>
          {loading ? "Loading…" : "Load more"}
        </Button>
      )}
    </div>
  );
}

export function Chip({
  pressed,
  onClick,
  children,
}: {
  pressed: boolean;
  onClick: () => void;
  children: ReactNode;
}) {
  return (
    <button
      type="button"
      aria-pressed={pressed}
      onClick={onClick}
      className={cx(
        "h-9 rounded-full border px-4 font-medium transition-colors",
        pressed ? "border-ink bg-ink text-bg" : "border-line bg-surface text-ink hover:bg-surface2",
      )}
    >
      {children}
    </button>
  );
}

export function Stepper({ steps, current }: { steps: string[]; current: number }) {
  return (
    <ol className="mb-6 flex flex-wrap items-center gap-x-3 gap-y-2" aria-label="Progress">
      {steps.map((label, index) => {
        const state = index < current ? "done" : index === current ? "current" : "todo";
        return (
          <li
            key={label}
            className="flex items-center gap-2"
            aria-current={state === "current" ? "step" : undefined}
          >
            <span
              className={cx(
                "flex h-7 w-7 items-center justify-center rounded-full border text-small font-semibold",
                state === "current" && "border-accent bg-accent text-on-accent",
                state === "done" && "border-ok-fg text-ok-fg",
                state === "todo" && "border-muted text-muted",
              )}
            >
              {state === "done" ? "✓" : index + 1}
            </span>
            <span className={cx(state === "current" ? "font-semibold" : "text-muted")}>
              {label}
            </span>
            {state === "done" && <span className="sr-only">(done)</span>}
            {index < steps.length - 1 && <span aria-hidden="true" className="h-px w-6 bg-line" />}
          </li>
        );
      })}
    </ol>
  );
}

export function KeyValue({ label, children }: { label: ReactNode; children: ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-small text-muted">{label}</dt>
      <dd className="mt-0.5 break-words">{children}</dd>
    </div>
  );
}
