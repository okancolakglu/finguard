import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi, type MockInstance } from "vitest";

import * as endpoints from "@/api/endpoints";
import { ApiError } from "@/api/errors";
import type { TransferDraft } from "@/lib/idempotency";

import { useTransferSubmission } from "./useTransferSubmission";

const draft: TransferDraft = {
  sourceAccountId: "11111111-1111-4111-8111-111111111111",
  destinationAccountId: "22222222-2222-4222-8222-222222222222",
  amount: "125.50",
  description: "Dinner",
};

const transfer = {
  id: "33333333-3333-4333-8333-333333333333",
  status: "COMPLETED" as const,
  amount: "125.5000",
  currency: "EUR",
  source_account_id: draft.sourceAccountId,
  destination_account_id: draft.destinationAccountId,
  description: "Dinner",
  created_at: "2026-12-17T10:00:00Z",
  completed_at: "2026-12-17T10:00:00Z",
};

function wrapper({ children }: { children: ReactNode }) {
  return <QueryClientProvider client={new QueryClient()}>{children}</QueryClientProvider>;
}

let createTransfer: MockInstance<typeof endpoints.createTransfer>;

beforeEach(() => {
  createTransfer = vi.spyOn(endpoints, "createTransfer");
});

const keys = () => createTransfer.mock.calls.map((call) => call[1]);

describe("useTransferSubmission", () => {
  it("reuses the Idempotency-Key on retry and counts replays", async () => {
    createTransfer
      .mockResolvedValueOnce({ transfer, replayed: false })
      .mockResolvedValueOnce({ transfer, replayed: true });
    const { result } = renderHook(() => useTransferSubmission(), { wrapper });

    act(() => {
      result.current.submit(draft);
    });
    await waitFor(() => {
      expect(result.current.transfer).not.toBeNull();
    });
    act(() => {
      result.current.retry();
    });
    await waitFor(() => {
      expect(result.current.replays).toBe(1);
    });

    expect(keys()).toHaveLength(2);
    expect(keys()[0]).toBe(keys()[1]);
    expect(keys()[0]).toMatch(/^[0-9a-f-]{36}$/);
    expect(createTransfer.mock.calls[0]?.[0]).toEqual({
      source_account_id: draft.sourceAccountId,
      destination_account_id: draft.destinationAccountId,
      amount: "125.50",
      description: "Dinner",
    });
  });

  it("keeps the key after a retryable failure", async () => {
    createTransfer
      .mockRejectedValueOnce(
        new ApiError({ status: 503, code: "lock_timeout", message: "Busy", retryAfter: 1 }),
      )
      .mockResolvedValueOnce({ transfer, replayed: false });
    const { result } = renderHook(() => useTransferSubmission(), { wrapper });

    act(() => {
      result.current.submit(draft);
    });
    await waitFor(() => {
      expect(result.current.error?.code).toBe("lock_timeout");
    });
    act(() => {
      result.current.retry();
    });
    await waitFor(() => {
      expect(result.current.transfer?.status).toBe("COMPLETED");
    });

    expect(keys()[0]).toBe(keys()[1]);
    expect(result.current.error).toBeNull();
  });

  it("uses a new key for a new submission after editing", async () => {
    createTransfer.mockResolvedValue({ transfer, replayed: false });
    const { result } = renderHook(() => useTransferSubmission(), { wrapper });

    act(() => {
      result.current.submit(draft);
    });
    await waitFor(() => {
      expect(result.current.transfer).not.toBeNull();
    });
    act(() => {
      result.current.reset();
      result.current.submit({ ...draft, amount: "99.00" });
    });
    await waitFor(() => {
      expect(createTransfer).toHaveBeenCalledTimes(2);
    });

    expect(keys()[0]).not.toBe(keys()[1]);
  });
});
