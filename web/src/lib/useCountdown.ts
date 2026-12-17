import { useEffect, useState } from "react";

import type { ApiError } from "@/api/errors";

/** Whole seconds until `retryAt` (epoch ms), never more than `maxSeconds`; 0 when due. */
export function useCountdown(retryAt: number | null, maxSeconds: number): number {
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    if (retryAt === null) return;
    const timer = window.setInterval(() => {
      const time = Date.now();
      setNow(time);
      if (time >= retryAt) window.clearInterval(timer);
    }, 250);
    return () => {
      window.clearInterval(timer);
    };
  }, [retryAt]);

  if (retryAt === null) return 0;
  return Math.min(maxSeconds, Math.max(0, Math.ceil((retryAt - now) / 1000)));
}

/** The Retry-After countdown of an error (0 without one). */
export function useRetryCountdown(error: ApiError | null): number {
  return useCountdown(error?.retryAt ?? null, error?.retryAfter ?? 0);
}
