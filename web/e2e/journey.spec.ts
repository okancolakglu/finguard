import { expect, test } from "@playwright/test";

import {
  ADMIN_EMAIL,
  ANALYST_EMAIL,
  DEMO_PASSWORD,
  PASSWORD,
  login,
  openAccount,
  registerUser,
  signIn,
  uniqueEmail,
} from "./support";

test("register, fund, send, replay, get flagged, approved by an analyst, see the ledger", async ({
  browser,
  page,
  request,
}) => {
  // Two recipients who already have EUR accounts.
  const bob = await registerUser(request, "bob");
  const bobAccount = await openAccount(request, bob);
  const carol = await registerUser(request, "carol");
  const carolAccount = await openAccount(request, carol);

  // Register and sign in through the UI.
  const email = uniqueEmail("ada");
  await page.goto("/");
  await page.getByRole("tab", { name: "Create account" }).click();
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await expect(page.getByText("12 to 128 characters (met)")).toBeAttached();
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByText("Account created. Sign in to continue.")).toBeVisible();
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page).toHaveURL(/\/home$/);

  // Open an account.
  await page.getByRole("button", { name: "Open your first account" }).click();
  const dialog = page.getByRole("dialog", { name: "Open account" });
  await dialog.getByLabel("Currency").selectOption("EUR");
  await dialog.getByRole("button", { name: "Open account" }).click();
  await expect(page.getByRole("heading", { name: "EUR account" })).toBeVisible();
  const ada = await login(request, email);
  const accounts = (await (
    await request.get("/api/v1/accounts", { headers: { Authorization: `Bearer ${ada.token}` } })
  ).json()) as { id: string }[];
  const adaAccount = accounts[0]?.id ?? "";

  // The admin deposits through the admin console.
  const adminContext = await browser.newContext();
  const adminPage = await adminContext.newPage();
  await signIn(adminPage, ADMIN_EMAIL, DEMO_PASSWORD);
  await expect(adminPage).toHaveURL(/\/admin$/);
  await adminPage.getByLabel("Account ID").fill(adaAccount);
  await adminPage.getByLabel("Amount").fill("10000.00");
  await adminPage.getByRole("button", { name: "Deposit", exact: true }).click();
  await expect(adminPage.getByText("Deposit booked")).toBeVisible();
  await adminContext.close();

  // A completed transfer.
  await page.reload();
  await expect(page.getByText("10,000.0000").first()).toBeVisible();
  await page.getByRole("link", { name: "Send" }).first().click();
  await expect(page.getByRole("heading", { name: "New transfer" })).toBeVisible();
  await page.getByLabel("Recipient account ID").fill(bobAccount);
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByLabel("Amount (EUR)").fill("125.50");
  await page.getByLabel("Description (optional)").fill("Dinner");
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByRole("button", { name: /^Send/ }).click();
  await expect(page.getByText("Transfer completed")).toBeVisible();
  const key = await page
    .locator("code", { hasText: /^[0-9a-f-]{36}$/ })
    .first()
    .textContent();

  // Replay: same key, the stored response, no money moved again.
  await page.getByRole("button", { name: "Retry (same key)" }).click();
  await expect(page.getByText("Replayed 1 time(s).")).toBeVisible();
  await expect(page.locator("code", { hasText: key ?? "" }).first()).toBeVisible();
  await page.getByRole("link", { name: "Home" }).first().click();
  await expect(page.getByText("9,874.5000").first()).toBeVisible();

  // A large first payment to a new recipient is held for review.
  await page.getByRole("link", { name: "Send" }).first().click();
  await expect(page.getByRole("heading", { name: "New transfer" })).toBeVisible();
  await page.getByLabel("Recipient account ID").fill(carolAccount);
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByLabel("Amount (EUR)").fill("6000.00");
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByRole("button", { name: /^Send/ }).click();
  await expect(page.getByText("Under review", { exact: true }).first()).toBeVisible();
  await expect(page.getByText(/6,000\.0000 EUR is reserved/)).toBeVisible();
  // Customers never see scores or rule names.
  await expect(page.getByText(/NEW_RECIPIENT|score/i)).toHaveCount(0);

  // The analyst reviews it from the queue and approves.
  const analystContext = await browser.newContext();
  const analystPage = await analystContext.newPage();
  await signIn(analystPage, ANALYST_EMAIL, DEMO_PASSWORD);
  await expect(analystPage).toHaveURL(/\/fraud$/);
  const analyst = await login(request, ANALYST_EMAIL, DEMO_PASSWORD);
  const transfers = (await (
    await request.get("/api/v1/transfers?status=FLAGGED", {
      headers: { Authorization: `Bearer ${ada.token}` },
    })
  ).json()) as { items: { id: string }[] };
  const flaggedId = transfers.items[0]?.id ?? "";
  const alerts = (await (
    await request.get("/api/v1/fraud/alerts?review_status=OPEN&limit=200", {
      headers: { Authorization: `Bearer ${analyst.token}` },
    })
  ).json()) as { items: { id: string; transaction_id: string }[] };
  const alertId = alerts.items.find((item) => item.transaction_id === flaggedId)?.id ?? "";
  await analystPage.goto(`/fraud/alerts/${alertId}`);
  await expect(analystPage.getByText("New recipient, large amount")).toBeVisible();
  await analystPage.getByLabel("Review note (required)").fill("Customer confirmed by phone.");
  await analystPage.getByRole("button", { name: "Approve" }).click();
  await expect(analystPage.getByText("Approved: settled")).toBeVisible();
  await analystContext.close();

  // The ledger shows both debits; nothing is held any more.
  await page.getByRole("link", { name: "Home" }).first().click();
  await page.getByRole("link", { name: "EUR account" }).click();
  const ledger = page.getByRole("table");
  await expect(ledger.getByText("−6,000.0000")).toBeVisible();
  await expect(ledger.getByText("−125.5000")).toBeVisible();
  await expect(ledger.getByText("+10,000.0000")).toBeVisible();
  await expect(page.getByText("3,874.5000").first()).toBeVisible();
  await expect(page.getByText(/^Held/)).toHaveCount(0);
});
