import type { ReactNode } from "react";

import { describeError, type ApiError } from "@/api/errors";

import { Alert } from "./Alert";
import { CopyId } from "./CopyId";

/**
 * Every error shows its message, HTTP status and code, and the request_id with a Copy
 * button so support can find the log line. `secondsLeft` is the Retry-After countdown.
 */
export function ErrorAlert({
  error,
  secondsLeft = 0,
  children,
}: {
  error: ApiError;
  secondsLeft?: number;
  children?: ReactNode;
}) {
  const view = describeError(error);
  return (
    <div role="alert">
      <Alert tone={view.tone === "frozen" ? "frozen" : view.tone} title={view.title}>
        <p className="text-ink">{error.message}</p>
        {secondsLeft > 0 && (
          <p className="mt-1 font-semibold text-ink">
            Try again in <span className="font-mono tabular">{secondsLeft}</span> s
          </p>
        )}
        {error.simulated && (
          <p className="mt-1 text-small">Simulated by the demo tools. Nothing was sent.</p>
        )}
        <p className="mt-2 font-mono text-small">
          {error.status > 0 ? `${error.status} ` : ""}
          {error.code}
        </p>
        {error.requestId !== null && (
          <p className="mt-1 flex flex-wrap items-center gap-2 text-small">
            <span className="font-mono">request_id</span>
            <CopyId value={error.requestId} label="request id" />
          </p>
        )}
        {children}
      </Alert>
    </div>
  );
}
