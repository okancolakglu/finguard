import { ApiError, errorFromResponse, networkError } from "./errors";
import type { components } from "./schema";

type TokenResponse = components["schemas"]["TokenResponse"];

// The access token lives in memory only. The refresh token is kept in sessionStorage so a
// page reload keeps the session; it dies with the tab (trade-off in docs/adr).
const REFRESH_KEY = "finguard.refresh_token";
export const REFRESH_PATH = "/api/v1/auth/refresh";

export type SessionEnd = "expired" | "signed_out";
type Listener = (reason: SessionEnd) => void;

let accessToken: string | null = null;
let refreshInFlight: Promise<string> | null = null;
const listeners = new Set<Listener>();

export function getAccessToken(): string | null {
  return accessToken;
}

export function getRefreshToken(): string | null {
  return sessionStorage.getItem(REFRESH_KEY);
}

export function storeTokens(tokens: TokenResponse): void {
  accessToken = tokens.access_token;
  sessionStorage.setItem(REFRESH_KEY, tokens.refresh_token);
}

export function endSession(reason: SessionEnd): void {
  const hadSession = accessToken !== null || getRefreshToken() !== null;
  accessToken = null;
  sessionStorage.removeItem(REFRESH_KEY);
  if (hadSession) {
    listeners.forEach((listener) => {
      listener(reason);
    });
  }
}

export function onSessionEnd(listener: Listener): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

async function rotate(refreshToken: string): Promise<string> {
  let response: Response;
  try {
    response = await fetch(REFRESH_PATH, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify({ refresh_token: refreshToken }),
    });
  } catch {
    throw networkError();
  }
  if (!response.ok) {
    const error = await errorFromResponse(response);
    // 401: expired, revoked or reused (the server then revoked the whole family).
    if (error.status === 401) endSession("expired");
    throw error;
  }
  const tokens = (await response.json()) as TokenResponse;
  storeTokens(tokens);
  return tokens.access_token;
}

/**
 * Exchanges the refresh token for a new pair. Concurrent callers share one request:
 * the server rotates on every refresh, so two parallel refreshes would look like reuse
 * and revoke the session.
 */
export function refreshAccessToken(): Promise<string> {
  if (refreshInFlight) return refreshInFlight;
  const refreshToken = getRefreshToken();
  if (refreshToken === null) {
    return Promise.reject(
      new ApiError({ status: 401, code: "invalid_token", message: "Not signed in." }),
    );
  }
  refreshInFlight = rotate(refreshToken).finally(() => {
    refreshInFlight = null;
  });
  return refreshInFlight;
}
