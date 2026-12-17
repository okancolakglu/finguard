import type { components } from "./schema";

type ErrorResponse = components["schemas"]["ErrorResponse"];

/** An API failure carrying the error envelope `{"error": {code, message, request_id}}`. */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly requestId: string | null;
  /** Seconds from the Retry-After header, when the server sent one. */
  readonly retryAfter: number | null;
  /** When Retry-After elapses (epoch ms), fixed when the response arrived. */
  readonly retryAt: number | null;
  /** True when the demo tools produced this error and nothing was sent. */
  readonly simulated: boolean;

  constructor(init: {
    status: number;
    code: string;
    message: string;
    requestId?: string | null;
    retryAfter?: number | null;
    simulated?: boolean;
  }) {
    super(init.message);
    this.name = "ApiError";
    this.status = init.status;
    this.code = init.code;
    this.requestId = init.requestId ?? null;
    this.retryAfter = init.retryAfter ?? null;
    this.retryAt = this.retryAfter === null ? null : Date.now() + this.retryAfter * 1000;
    this.simulated = init.simulated ?? false;
  }
}

const FALLBACK_CODE: Record<number, string> = {
  400: "bad_request",
  401: "invalid_token",
  403: "permission_denied",
  404: "not_found",
  409: "conflict",
  413: "payload_too_large",
  422: "validation_error",
  429: "rate_limit_exceeded",
  503: "service_unavailable",
};

export function parseRetryAfter(value: string | null): number | null {
  if (value === null || !/^\d+$/.test(value.trim())) return null;
  return Number.parseInt(value, 10);
}

function isEnvelope(body: unknown): body is ErrorResponse {
  if (typeof body !== "object" || body === null || !("error" in body)) return false;
  const error = body.error;
  return typeof error === "object" && error !== null && "code" in error && "message" in error;
}

export async function errorFromResponse(response: Response): Promise<ApiError> {
  let body: unknown = null;
  try {
    body = await response.json();
  } catch {
    // Not JSON (for example a proxy error page): fall back to the status code.
  }
  const retryAfter = parseRetryAfter(response.headers.get("Retry-After"));
  if (isEnvelope(body)) {
    return new ApiError({
      status: response.status,
      code: body.error.code,
      message: body.error.message,
      requestId: body.error.request_id,
      retryAfter,
    });
  }
  return new ApiError({
    status: response.status,
    code: FALLBACK_CODE[response.status] ?? "http_error",
    message: response.statusText || `HTTP ${response.status}`,
    requestId: response.headers.get("X-Request-ID"),
    retryAfter,
  });
}

export function networkError(): ApiError {
  return new ApiError({
    status: 0,
    code: "network_error",
    message: "The server could not be reached. Check your connection.",
  });
}

export type ErrorTone = "bad" | "hold" | "frozen";
/** What the screen offers: edit the input, retry the same request, wait, or sign in. */
export type ErrorAction = "edit" | "retry" | "wait" | "signin" | "none";

export interface ErrorView {
  title: string;
  tone: ErrorTone;
  action: ErrorAction;
}

const VIEWS: Record<string, ErrorView> = {
  insufficient_funds: { title: "Insufficient funds", tone: "bad", action: "edit" },
  account_not_active: { title: "Account frozen", tone: "frozen", action: "edit" },
  settlement_blocked: { title: "Settlement blocked", tone: "frozen", action: "none" },
  currency_mismatch: { title: "Currencies differ", tone: "bad", action: "edit" },
  same_account_transfer: { title: "Same account", tone: "bad", action: "edit" },
  amount_exceeds_limit: { title: "Amount too large", tone: "bad", action: "edit" },
  account_not_found: { title: "Account not found", tone: "bad", action: "edit" },
  validation_error: { title: "Check the details", tone: "bad", action: "edit" },
  idempotency_key_reused: { title: "Key used for another transfer", tone: "bad", action: "edit" },
  payload_too_large: { title: "Request too large", tone: "bad", action: "edit" },
  rate_limit_exceeded: { title: "Too many requests", tone: "hold", action: "retry" },
  too_many_login_attempts: { title: "Sign-in locked for now", tone: "hold", action: "wait" },
  idempotency_key_in_use: { title: "Already in progress", tone: "hold", action: "retry" },
  lock_timeout: { title: "The system is busy", tone: "hold", action: "retry" },
  statement_timeout: { title: "The system is busy", tone: "hold", action: "retry" },
  service_unavailable: { title: "Service unavailable", tone: "hold", action: "retry" },
  network_error: { title: "Cannot reach FinGuard", tone: "hold", action: "retry" },
  invalid_token: { title: "Session expired", tone: "hold", action: "signin" },
  refresh_token_reused: { title: "Session ended", tone: "hold", action: "signin" },
  invalid_credentials: { title: "Sign-in failed", tone: "bad", action: "edit" },
  four_eyes_violation: { title: "Four-eyes rule", tone: "hold", action: "none" },
  transaction_already_reviewed: { title: "Already reviewed", tone: "hold", action: "none" },
  transaction_not_reviewable: { title: "Not under review", tone: "hold", action: "none" },
  permission_denied: { title: "Not allowed", tone: "bad", action: "none" },
};

export function describeError(error: ApiError): ErrorView {
  return VIEWS[error.code] ?? { title: "Something went wrong", tone: "bad", action: "none" };
}

/**
 * Whether repeating the identical request is safe and may succeed: the server either
 * did nothing (429, 503, network) or is still working on this key (409 in use).
 */
export function isSafeToRetry(error: ApiError): boolean {
  return describeError(error).action === "retry";
}
