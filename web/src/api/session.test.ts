import { afterEach, beforeEach, describe, expect, it, vi, type Mock } from "vitest";

import { apiGet } from "./client";
import { ApiError } from "./errors";
import {
  endSession,
  getAccessToken,
  getRefreshToken,
  onSessionEnd,
  refreshAccessToken,
  storeTokens,
} from "./session";

const tokens = (access: string, refresh: string) => ({
  access_token: access,
  refresh_token: refresh,
  token_type: "bearer" as const,
  expires_in: 900,
});

function json(status: number, body: unknown) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const invalidToken = {
  error: { code: "invalid_token", message: "Token expired.", request_id: "r1" },
};

let fetchMock: Mock<(url: string, init: RequestInit) => Promise<Response>>;

beforeEach(() => {
  fetchMock = vi.fn<(url: string, init: RequestInit) => Promise<Response>>();
  vi.stubGlobal("fetch", fetchMock);
  storeTokens(tokens("access-1", "refresh-1"));
});

afterEach(() => {
  vi.unstubAllGlobals();
  endSession("signed_out");
});

describe("refreshAccessToken", () => {
  it("shares one request between concurrent callers", async () => {
    fetchMock.mockResolvedValueOnce(json(200, tokens("access-2", "refresh-2")));

    const results = await Promise.all([
      refreshAccessToken(),
      refreshAccessToken(),
      refreshAccessToken(),
    ]);

    expect(results).toEqual(["access-2", "access-2", "access-2"]);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("/api/v1/auth/refresh");
    expect(JSON.parse(init.body as string)).toEqual({ refresh_token: "refresh-1" });
    expect(getAccessToken()).toBe("access-2");
    expect(getRefreshToken()).toBe("refresh-2");
  });

  it("ends the session when the refresh token was reused or expired", async () => {
    const ended = vi.fn();
    const unsubscribe = onSessionEnd(ended);
    fetchMock.mockResolvedValueOnce(
      json(401, {
        error: { code: "refresh_token_reused", message: "Reused.", request_id: "r2" },
      }),
    );

    await expect(refreshAccessToken()).rejects.toMatchObject({ code: "refresh_token_reused" });

    expect(ended).toHaveBeenCalledWith("expired");
    expect(getAccessToken()).toBeNull();
    expect(getRefreshToken()).toBeNull();
    unsubscribe();
  });

  it("keeps the session on a transient failure", async () => {
    fetchMock.mockRejectedValueOnce(new TypeError("offline"));

    await expect(refreshAccessToken()).rejects.toMatchObject({ code: "network_error" });

    expect(getRefreshToken()).toBe("refresh-1");
  });
});

describe("apiRequest and 401", () => {
  it("refreshes once and retries the request with the new token", async () => {
    fetchMock
      .mockResolvedValueOnce(json(401, invalidToken))
      .mockResolvedValueOnce(json(200, tokens("access-2", "refresh-2")))
      .mockResolvedValueOnce(json(200, { id: "me" }));

    await expect(apiGet("/users/me")).resolves.toEqual({ id: "me" });

    const authorizations = fetchMock.mock.calls
      .filter(([url]) => url === "/api/v1/users/me")
      .map(([, init]) => (init as RequestInit & { headers: Record<string, string> }).headers);
    expect(authorizations.map((headers) => headers.Authorization)).toEqual([
      "Bearer access-1",
      "Bearer access-2",
    ]);
  });

  it("retries at most once", async () => {
    fetchMock
      .mockResolvedValueOnce(json(401, invalidToken))
      .mockResolvedValueOnce(json(200, tokens("access-2", "refresh-2")))
      .mockResolvedValueOnce(json(401, invalidToken));

    await expect(apiGet("/users/me")).rejects.toBeInstanceOf(ApiError);
    expect(fetchMock).toHaveBeenCalledTimes(3);
  });

  it("parallel 401s trigger a single refresh", async () => {
    fetchMock.mockImplementation((url: string, init: RequestInit) => {
      if (url === "/api/v1/auth/refresh") {
        return Promise.resolve(json(200, tokens("access-2", "refresh-2")));
      }
      const headers = init.headers as Record<string, string>;
      return Promise.resolve(
        headers.Authorization === "Bearer access-2"
          ? json(200, { ok: url })
          : json(401, invalidToken),
      );
    });

    await Promise.all([apiGet("/accounts"), apiGet("/transfers"), apiGet("/users/me")]);

    const refreshes = fetchMock.mock.calls.filter(([url]) => url === "/api/v1/auth/refresh");
    expect(refreshes).toHaveLength(1);
  });

  it("fails with the original 401 when the refresh fails", async () => {
    fetchMock
      .mockResolvedValueOnce(json(401, invalidToken))
      .mockResolvedValueOnce(json(401, invalidToken));

    await expect(apiGet("/users/me")).rejects.toMatchObject({ status: 401, code: "invalid_token" });
    expect(getRefreshToken()).toBeNull();
  });
});
