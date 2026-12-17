import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { ApiError } from "@/api/errors";

import { ErrorAlert } from "./ErrorAlert";
import { ToastProvider } from "./Toast";

describe("ErrorAlert", () => {
  it("shows the message, status, code, request id and countdown", () => {
    const error = new ApiError({
      status: 429,
      code: "rate_limit_exceeded",
      message: "Too many transfers.",
      requestId: "req_9d41c0e27a",
      retryAfter: 30,
    });
    render(
      <ToastProvider>
        <ErrorAlert error={error} secondsLeft={30} />
      </ToastProvider>,
    );

    const alert = screen.getByRole("alert");
    expect(alert).toHaveTextContent("Too many requests");
    expect(alert).toHaveTextContent("Too many transfers.");
    expect(alert).toHaveTextContent("429 rate_limit_exceeded");
    expect(alert).toHaveTextContent("req_9d41c0e27a");
    expect(alert).toHaveTextContent("Try again in 30 s");
    expect(screen.getByRole("button", { name: "Copy request id" })).toBeEnabled();
  });
});
