import { apiGet, apiRequest, apiSend, query } from "./client";
import { errorFromResponse, networkError } from "./errors";
import type { components } from "./schema";
import { endSession, getRefreshToken, storeTokens } from "./session";

type S = components["schemas"];
export type User = S["UserResponse"];
export type Role = S["Role"];
export type Currency = S["Currency"];
export type Account = S["AccountResponse"];
export type AccountStatus = S["AccountStatus"];
export type LedgerEntry = S["LedgerEntryResponse"];
export type LedgerPage = S["LedgerPageResponse"];
export type Transfer = S["TransferResponse"];
export type TransferPage = S["TransferPageResponse"];
export type TransferStatus = S["TransactionStatus"];
export type StaffTransfer = S["StaffTransferResponse"];
export type FraudAlert = S["FraudAlertResponse"];
export type FraudAlertPage = S["FraudAlertPageResponse"];
export type FraudAlertDetail = S["FraudAlertDetailResponse"];
export type ReviewStatus = S["AlertReviewStatus"];
export type RuleResult = S["RuleResultResponse"];
export type ReviewResponse = S["ReviewResponse"];
export type FraudStats = S["FraudStatsResponse"];
export type DepositResponse = S["DepositResponse"];
export type LedgerVerification = S["LedgerVerificationResponse"];
export type Readiness = S["ReadinessResponse"];

export const CURRENCIES: readonly Currency[] = ["EUR", "USD", "GBP", "TRY"];
export const PAGE_SIZE = 20;

// ---- auth -------------------------------------------------------------------------

export async function login(email: string, password: string): Promise<void> {
  const tokens = await apiSend<S["TokenResponse"]>(
    "POST",
    "/auth/login",
    { email, password },
    { auth: false },
  );
  storeTokens(tokens);
}

export function register(email: string, password: string): Promise<User> {
  return apiSend<User>("POST", "/auth/register", { email, password }, { auth: false });
}

/** Revokes the refresh token's family server-side; the local session ends regardless. */
export async function logout(): Promise<void> {
  const refreshToken = getRefreshToken();
  try {
    if (refreshToken !== null) {
      await apiSend("POST", "/auth/logout", { refresh_token: refreshToken }, { auth: false });
    }
  } catch {
    // Signing out locally must never fail; an unrevoked token still expires.
  } finally {
    endSession("signed_out");
  }
}

export const getMe = (signal?: AbortSignal) => apiGet<User>("/users/me", signal);

// ---- accounts and ledger ----------------------------------------------------------

export const listAccounts = (signal?: AbortSignal) => apiGet<Account[]>("/accounts", signal);
export const getAccount = (id: string, signal?: AbortSignal) =>
  apiGet<Account>(`/accounts/${encodeURIComponent(id)}`, signal);
export const openAccount = (currency: Currency) =>
  apiSend<Account>("POST", "/accounts", { currency });
export const getLedger = (id: string, cursor: string | null, signal?: AbortSignal) =>
  apiGet<LedgerPage>(
    `/accounts/${encodeURIComponent(id)}/ledger${query({ cursor, limit: PAGE_SIZE })}`,
    signal,
  );

// ---- transfers --------------------------------------------------------------------

export const listTransfers = (
  status: TransferStatus | null,
  cursor: string | null,
  limit: number = PAGE_SIZE,
  signal?: AbortSignal,
) => apiGet<TransferPage>(`/transfers${query({ status, cursor, limit })}`, signal);

export const getTransfer = (id: string, signal?: AbortSignal) =>
  apiGet<Transfer>(`/transfers/${encodeURIComponent(id)}`, signal);

export const getStaffTransfer = (id: string, signal?: AbortSignal) =>
  apiGet<StaffTransfer>(`/transfers/${encodeURIComponent(id)}`, signal);

export interface TransferOutcome {
  transfer: Transfer;
  /** The server answered from its idempotency store: no money moved this time. */
  replayed: boolean;
}

export async function createTransfer(
  body: S["TransferRequest"],
  idempotencyKey: string,
  clientLocation: string | null,
): Promise<TransferOutcome> {
  const headers: Record<string, string> = { "Idempotency-Key": idempotencyKey };
  if (clientLocation !== null) headers["X-Client-Location"] = clientLocation;
  const result = await apiRequest<Transfer>("/transfers", { method: "POST", body, headers });
  return {
    transfer: result.data,
    replayed: result.headers.get("Idempotent-Replayed") === "true",
  };
}

// ---- fraud ------------------------------------------------------------------------

export interface AlertFilters {
  reviewStatus: ReviewStatus | null;
  ruleCode: string | null;
  from: string | null;
}

export const listAlerts = (filters: AlertFilters, cursor: string | null, signal?: AbortSignal) =>
  apiGet<FraudAlertPage>(
    `/fraud/alerts${query({
      review_status: filters.reviewStatus,
      rule_code: filters.ruleCode,
      from: filters.from,
      cursor,
      limit: PAGE_SIZE,
    })}`,
    signal,
  );

export const getAlert = (id: string, signal?: AbortSignal) =>
  apiGet<FraudAlertDetail>(`/fraud/alerts/${encodeURIComponent(id)}`, signal);

export type Decision = "approve" | "reject";

export const reviewTransaction = (transactionId: string, decision: Decision, note: string) =>
  apiSend<ReviewResponse>(
    "POST",
    `/fraud/transactions/${encodeURIComponent(transactionId)}/${decision}`,
    { note },
  );

export const getFraudStats = (from: string | null, signal?: AbortSignal) =>
  apiGet<FraudStats>(`/fraud/stats${query({ from })}`, signal);

// ---- admin ------------------------------------------------------------------------

export const deposit = (accountId: string, amount: string, reference: string | null) =>
  apiSend<DepositResponse>("POST", `/admin/accounts/${encodeURIComponent(accountId)}/deposit`, {
    amount,
    reference,
  });

export const setAccountStatus = (accountId: string, status: AccountStatus) =>
  apiSend<Account>("PATCH", `/admin/accounts/${encodeURIComponent(accountId)}/status`, {
    status,
  });

export const changeRole = (userId: string, role: Role) =>
  apiSend<User>("PATCH", `/users/${encodeURIComponent(userId)}/role`, { role });

export const verifyLedger = () => apiGet<LedgerVerification>("/admin/ledger/verify");

// ---- health (public; readiness answers 503 with the same body) ---------------------

export async function getHealth(
  signal?: AbortSignal,
): Promise<{ live: boolean; ready: Readiness }> {
  try {
    const [live, ready] = await Promise.all([
      fetch("/api/v1/health/live", { signal: signal ?? null }),
      fetch("/api/v1/health/ready", { signal: signal ?? null }),
    ]);
    if (!ready.ok && ready.status !== 503) throw await errorFromResponse(ready);
    return { live: live.ok, ready: (await ready.json()) as Readiness };
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    if (error instanceof Error && error.name === "ApiError") throw error;
    throw networkError();
  }
}
