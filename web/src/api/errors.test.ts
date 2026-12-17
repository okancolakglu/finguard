import { describe, expect, it } from "vitest";

import {
  ApiError,
  describeError,
  errorFromResponse,
  isSafeToRetry,
  parseRetryAfter,
} from "./errors";

function jsonResponse(status: number, body: unknown, headers: Record<string, string> = {}) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", ...headers },
  });
}

describe("errorFromResponse", () => {
  it("reads the error envelope and Retry-After", async () => {
    const error = await errorFromResponse(
      jsonResponse(
        429,
        { error: { code: "rate_limit_exceeded", message: "Slow down.", request_id: "req-1" } },
        { "Retry-After": "17" },
      ),
    );
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({
      status: 429,
      code: "rate_limit_exceeded",
      message: "Slow down.",
      requestId: "req-1",
      retryAfter: 17,
    });
    expect(error.retryAt).toBeGreaterThan(Date.now());
  });

  it("falls back to the status when the body is not an envelope", async () => {
    const error = await errorFromResponse(
      new Response("<html>Request Entity Too Large</html>", {
        status: 413,
        statusText: "Payload Too Large",
      }),
    );
    expect(error).toMatchObject({ status: 413, code: "payload_too_large", requestId: null });
    expect(error.retryAfter).toBeNull();
  });
});

describe("parseRetryAfter", () => {
  it("accepts whole seconds only", () => {
    expect(parseRetryAfter("60")).toBe(60);
    expect(parseRetryAfter(null)).toBeNull();
    expect(parseRetryAfter("Wed, 21 Oct 2026 07:28:00 GMT")).toBeNull();
  });
});

describe("error mapping", () => {
  const make = (status: number, code: string) => new ApiError({ status, code, message: "x" });

  it.each([
    [422, "insufficient_funds", "edit", false],
    [422, "account_not_active", "edit", false],
    [422, "currency_mismatch", "edit", false],
    [422, "idempotency_key_reused", "edit", false],
    [413, "payload_too_large", "edit", false],
    [409, "idempotency_key_in_use", "retry", true],
    [429, "rate_limit_exceeded", "retry", true],
    [503, "lock_timeout", "retry", true],
    [503, "statement_timeout", "retry", true],
    [0, "network_error", "retry", true],
    [401, "invalid_token", "signin", false],
    [403, "four_eyes_violation", "none", false],
  ] as const)("%i %s -> %s", (status, code, action, safe) => {
    const error = make(status, code);
    expect(describeError(error).action).toBe(action);
    expect(isSafeToRetry(error)).toBe(safe);
  });

  it("shows a frozen account in the frozen tone, not as a failure", () => {
    expect(describeError(make(422, "account_not_active")).tone).toBe("frozen");
  });

  it("has a generic view for unknown codes", () => {
    expect(describeError(make(500, "internal_error"))).toEqual({
      title: "Something went wrong",
      tone: "bad",
      action: "none",
    });
  });
});
