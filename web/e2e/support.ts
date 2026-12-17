import { expect, type APIRequestContext, type Page } from "@playwright/test";

// Seeded by `make seed` (local-only demo accounts; the password is documented, not secret).
export const DEMO_PASSWORD = process.env.E2E_DEMO_PASSWORD ?? "demo copper kite 2026";
export const ADMIN_EMAIL = process.env.E2E_ADMIN_EMAIL ?? "admin@demo.example";
export const ANALYST_EMAIL = process.env.E2E_ANALYST_EMAIL ?? "analyst@demo.example";

const API = "/api/v1";

export function uniqueEmail(name: string): string {
  return `${name}-${Date.now()}-${Math.random().toString(16).slice(2, 6)}@e2e.example`;
}

export const PASSWORD = "e2e violet tram signal";

export interface Actor {
  email: string;
  token: string;
  userId: string;
}

async function ok<T>(response: Awaited<ReturnType<APIRequestContext["get"]>>): Promise<T> {
  expect(response.ok(), `${response.url()} -> ${response.status()} ${await response.text()}`).toBe(
    true,
  );
  return (await response.json()) as T;
}

export async function login(
  request: APIRequestContext,
  email: string,
  password = PASSWORD,
): Promise<Actor> {
  const tokens = await ok<{ access_token: string }>(
    await request.post(`${API}/auth/login`, { data: { email, password } }),
  );
  const me = await ok<{ id: string }>(
    await request.get(`${API}/users/me`, {
      headers: { Authorization: `Bearer ${tokens.access_token}` },
    }),
  );
  return { email, token: tokens.access_token, userId: me.id };
}

export async function registerUser(request: APIRequestContext, name: string): Promise<Actor> {
  const email = uniqueEmail(name);
  await ok(await request.post(`${API}/auth/register`, { data: { email, password: PASSWORD } }));
  return login(request, email);
}

const auth = (actor: Actor) => ({ Authorization: `Bearer ${actor.token}` });

export async function openAccount(request: APIRequestContext, actor: Actor): Promise<string> {
  const account = await ok<{ id: string }>(
    await request.post(`${API}/accounts`, { headers: auth(actor), data: { currency: "EUR" } }),
  );
  return account.id;
}

export async function deposit(
  request: APIRequestContext,
  admin: Actor,
  accountId: string,
  amount: string,
): Promise<void> {
  await ok(
    await request.post(`${API}/admin/accounts/${accountId}/deposit`, {
      headers: auth(admin),
      data: { amount, reference: "e2e funding" },
    }),
  );
}

export async function setRole(
  request: APIRequestContext,
  admin: Actor,
  actor: Actor,
  role: "USER" | "ANALYST" | "ADMIN",
): Promise<void> {
  await ok(
    await request.patch(`${API}/users/${actor.userId}/role`, {
      headers: auth(admin),
      data: { role },
    }),
  );
}

export async function transfer(
  request: APIRequestContext,
  actor: Actor,
  body: { source: string; destination: string; amount: string },
) {
  return request.post(`${API}/transfers`, {
    headers: { ...auth(actor), "Idempotency-Key": crypto.randomUUID() },
    data: {
      source_account_id: body.source,
      destination_account_id: body.destination,
      amount: body.amount,
    },
  });
}

export async function openAlertFor(
  request: APIRequestContext,
  staff: Actor,
  transactionId: string,
): Promise<string> {
  const page = await ok<{ items: { id: string; transaction_id: string }[] }>(
    await request.get(`${API}/fraud/alerts?review_status=OPEN&limit=200`, { headers: auth(staff) }),
  );
  const alert = page.items.find((item) => item.transaction_id === transactionId);
  expect(alert, `an OPEN alert for ${transactionId}`).toBeDefined();
  return alert?.id ?? "";
}

/** Signs in through the form, as a person would. */
export async function signIn(page: Page, email: string, password = PASSWORD): Promise<void> {
  await page.goto("/");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
}
