import {
  useId,
  type InputHTMLAttributes,
  type ReactNode,
  type TextareaHTMLAttributes,
} from "react";

import { cx } from "./cx";

const CONTROL =
  "w-full rounded-field border border-line bg-surface px-3 text-ink placeholder:text-muted " +
  "aria-[invalid=true]:border-bad-fg";

interface FieldShellProps {
  label: ReactNode;
  hint?: ReactNode;
  error?: string | null;
  id: string;
  children: ReactNode;
}

function FieldShell({ label, hint, error, id, children }: FieldShellProps) {
  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={id} className="font-semibold">
        {label}
      </label>
      {children}
      {error ? (
        <p id={`${id}-error`} className="text-small text-bad-fg">
          {error}
        </p>
      ) : (
        hint !== undefined && (
          <p id={`${id}-hint`} className="text-small text-muted">
            {hint}
          </p>
        )
      )}
    </div>
  );
}

function describedBy(id: string, error: string | null | undefined, hint: ReactNode) {
  if (error) return `${id}-error`;
  return hint === undefined ? undefined : `${id}-hint`;
}

export interface FieldProps extends Omit<InputHTMLAttributes<HTMLInputElement>, "id"> {
  label: ReactNode;
  hint?: ReactNode;
  error?: string | null;
  mono?: boolean;
}

export function Field({ label, hint, error, mono, className, ...input }: FieldProps) {
  const id = useId();
  return (
    <FieldShell label={label} hint={hint} error={error ?? null} id={id}>
      <input
        id={id}
        aria-invalid={error ? true : undefined}
        aria-describedby={describedBy(id, error, hint)}
        className={cx(CONTROL, "h-11", mono && "font-mono tabular", className)}
        {...input}
      />
    </FieldShell>
  );
}

export interface TextAreaProps extends Omit<TextareaHTMLAttributes<HTMLTextAreaElement>, "id"> {
  label: ReactNode;
  hint?: ReactNode;
  error?: string | null;
}

export function TextArea({ label, hint, error, className, ...area }: TextAreaProps) {
  const id = useId();
  return (
    <FieldShell label={label} hint={hint} error={error ?? null} id={id}>
      <textarea
        id={id}
        aria-invalid={error ? true : undefined}
        aria-describedby={describedBy(id, error, hint)}
        className={cx(CONTROL, "min-h-24 py-2", className)}
        {...area}
      />
    </FieldShell>
  );
}

export interface SelectProps extends Omit<React.SelectHTMLAttributes<HTMLSelectElement>, "id"> {
  label: ReactNode;
}

export function Select({ label, className, children, ...select }: SelectProps) {
  const id = useId();
  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={id} className="font-semibold">
        {label}
      </label>
      <select id={id} className={cx(CONTROL, "h-11", className)} {...select}>
        {children}
      </select>
    </div>
  );
}
