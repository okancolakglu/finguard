import { devices, expect, test } from "@playwright/test";

import { DEMO_PASSWORD, signIn } from "./support";

const { viewport, userAgent, deviceScaleFactor, isMobile, hasTouch } = devices["iPhone 13"];
test.use({ viewport, userAgent, deviceScaleFactor, isMobile, hasTouch });

test("the customer screens work on a phone", async ({ page }) => {
  await signIn(page, "ada@demo.example", DEMO_PASSWORD);
  await expect(page).toHaveURL(/\/home$/);

  await expect(page.getByText("Demo environment: simulated money.")).toBeVisible();
  const bottomBar = page.getByRole("navigation", { name: "Primary" }).last();
  await expect(bottomBar).toBeVisible();
  await expect(bottomBar.getByRole("link", { name: "Send" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "EUR account" })).toBeVisible();

  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);

  await bottomBar.getByRole("link", { name: "Send" }).click();
  await expect(page.getByRole("heading", { name: "New transfer" })).toBeVisible();
  await expect(page.getByLabel("Recipient account ID")).toBeVisible();
});
