import type { ReactNode } from "react";

import { cx } from "./cx";

export function Card({
  title,
  actions,
  children,
  className,
  headingLevel = 2,
}: {
  title?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
  headingLevel?: 2 | 3;
}) {
  const Heading = headingLevel === 2 ? "h2" : "h3";
  return (
    <section
      className={cx("rounded-card border border-line bg-surface p-5 shadow-card", className)}
    >
      {(title !== undefined || actions !== undefined) && (
        <div className="mb-4 flex items-center justify-between gap-3">
          {title !== undefined && <Heading className="text-heading">{title}</Heading>}
          {actions}
        </div>
      )}
      {children}
    </section>
  );
}
