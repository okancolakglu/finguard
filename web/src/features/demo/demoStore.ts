import { useSyncExternalStore } from "react";

import { ApiError } from "@/api/errors";

// Demo tools are compiled in only when VITE_DEMO_TOOLS=true (local demos). Vite inlines
// the flag, so production bundles drop this code path.
export const DEMO_TOOLS = import.meta.env.VITE_DEMO_TOOLS === "true";

export interface ForcedError {
  status: number;
  code: string;
  message: string;
  retryAfter: number | null;
}

/** Errors the panel can force on the next transfer, without sending anything. */
export const FORCEABLE_ERRORS: readonly ForcedError[] = [
  {
    status: 422,
    code: "insufficient_funds",
    message: "The available balance is lower than the amount.",
    retryAfter: null,
  },
  {
    status: 422,
    code: "account_not_active",
    message: "The destination account is frozen.",
    retryAfter: null,
  },
  {
    status: 422,
    code: "currency_mismatch",
    message: "Both accounts must have the same currency.",
    retryAfter: null,
  },
  {
    status: 409,
    code: "idempotency_key_in_use",
    message: "A request with this Idempotency-Key is still being processed.",
    retryAfter: 2,
  },
  {
    status: 429,
    code: "rate_limit_exceeded",
    message: "Too many transfers. Try again later.",
    retryAfter: 30,
  },
  {
    status: 503,
    code: "lock_timeout",
    message: "The database is busy. Nothing was changed; retry with the same key.",
    retryAfter: 2,
  },
  {
    status: 413,
    code: "payload_too_large",
    message: "The request body is too large.",
    retryAfter: null,
  },
];

interface DemoState {
  /** ISO country sent as X-Client-Location on transfers; null sends nothing. */
  location: string | null;
  forcedError: ForcedError | null;
  hidden: boolean;
}

let state: DemoState = { location: null, forcedError: null, hidden: false };
const listeners = new Set<() => void>();

function set(patch: Partial<DemoState>) {
  state = { ...state, ...patch };
  listeners.forEach((listener) => {
    listener();
  });
}

export const demo = {
  setLocation: (location: string | null) => {
    set({ location });
  },
  forceError: (forcedError: ForcedError | null) => {
    set({ forcedError });
  },
  setHidden: (hidden: boolean) => {
    set({ hidden });
  },
  /** The header value for the next transfer (never outside demo builds). */
  location: () => (DEMO_TOOLS ? state.location : null),
  /** Takes the forced error, if any: it applies to one transfer only. */
  takeForcedError: (): ApiError | null => {
    if (!DEMO_TOOLS || state.forcedError === null) return null;
    const forced = state.forcedError;
    set({ forcedError: null });
    return new ApiError({
      ...forced,
      requestId: `simulated-${crypto.randomUUID().slice(0, 8)}`,
      simulated: true,
    });
  },
};

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function useDemoState(): DemoState {
  return useSyncExternalStore(subscribe, () => state);
}
