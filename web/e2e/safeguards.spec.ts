import { expect, test } from "@playwright/test";

import {
  ADMIN_EMAIL,
  DEMO_PASSWORD,
  PASSWORD,
  deposit,
  login,
  openAccount,
  openAlertFor,
  registerUser,
  setRole,
  signIn,
  transfer,
} from "./support";

test("an analyst cannot review a transfer they started (four-eyes)", async ({ page, request }) => {
  const admin = await login(request, ADMIN_EMAIL, DEMO_PASSWORD);
  const analyst = await registerUser(request, "erin");
  const analystAccount = await openAccount(request, analyst);
  const payee = await registerUser(request, "payee");
  const payeeAccount = await openAccount(request, payee);
  await deposit(request, admin, analystAccount, "8000.00");
  await setRole(request, admin, analyst, "ANALYST");

  const response = await transfer(request, analyst, {
    source: analystAccount,
    destination: payeeAccount,
    amount: "6000.00",
  });
  const flagged = (await response.json()) as { id: string; status: string };
  expect(flagged.status).toBe("FLAGGED");
  const alertId = await openAlertFor(request, analyst, flagged.id);

  await signIn(page, analyst.email, PASSWORD);
  await expect(page).toHaveURL(/\/fraud$/);
  await page.goto(`/fraud/alerts/${alertId}`);
  await expect(page.getByText("Four-eyes rule")).toBeVisible();
  await expect(page.getByText("You started this transfer")).toBeVisible();
  await expect(page.getByRole("button", { name: "Approve" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Reject" })).toHaveCount(0);
});

test("a rate-limited transfer counts down Retry-After and keeps its key", async ({
  page,
  request,
}) => {
  const admin = await login(request, ADMIN_EMAIL, DEMO_PASSWORD);
  const sender = await registerUser(request, "dave");
  const source = await openAccount(request, sender);
  const payee = await registerUser(request, "payee");
  const destination = await openAccount(request, payee);
  await deposit(request, admin, source, "50.00");

  // Use up the per-user transfer budget (rejected requests count too).
  for (let attempt = 0; attempt < 25; attempt += 1) {
    const response = await transfer(request, sender, { source, destination, amount: "1000.00" });
    if (response.status() === 429) break;
    expect(response.status()).toBe(422);
  }

  await signIn(page, sender.email);
  await page.getByRole("link", { name: "Send" }).first().click();
  await expect(page.getByRole("heading", { name: "New transfer" })).toBeVisible();
  await page.getByLabel("Recipient account ID").fill(destination);
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByLabel("Amount (EUR)").fill("1.00");
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByRole("button", { name: /^Send/ }).click();

  const alert = page.getByRole("alert");
  await expect(alert).toContainText("Too many requests");
  await expect(alert).toContainText("429 rate_limit_exceeded");
  await expect(alert).toContainText(/Try again in \d+ s/);
  await expect(alert).toContainText("request_id");
  const retry = page.getByRole("button", { name: /Retry in \d+ s/ });
  await expect(retry).toBeDisabled();
  const first = Number((await retry.textContent())?.match(/\d+/)?.[0]);
  await page.waitForTimeout(2_200);
  const later = Number((await retry.textContent())?.match(/\d+/)?.[0]);
  expect(later).toBeLessThan(first);
});
