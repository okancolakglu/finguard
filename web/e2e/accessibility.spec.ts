import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

import { ADMIN_EMAIL, ANALYST_EMAIL, DEMO_PASSWORD, signIn } from "./support";

async function expectNoViolations(page: Page, screen: string) {
  // Charts are decorative SVG with a table view; everything else must pass WCAG 2.1 AA.
  const results = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
    .exclude(".recharts-wrapper")
    .analyze();
  const summary = results.violations.map(
    (violation) =>
      `${violation.id}: ${violation.nodes.map((node) => node.target.join(" ")).join(", ")}`,
  );
  expect(summary, `${screen} has accessibility violations`).toEqual([]);
}

for (const theme of ["light", "dark"] as const) {
  test.describe(`${theme} theme`, () => {
    test.beforeEach(async ({ page }) => {
      await page.addInitScript((value) => {
        localStorage.setItem("finguard.theme", value);
      }, theme);
    });

    test("public and customer screens meet WCAG AA", async ({ page }) => {
      await page.goto("/");
      await expectNoViolations(page, "landing");
      await signIn(page, "ada@demo.example", DEMO_PASSWORD);
      await expect(page.getByRole("heading", { name: "EUR account" })).toBeVisible();
      await expectNoViolations(page, "dashboard");
      await page.getByRole("link", { name: "Transfers" }).first().click();
      await expect(page.getByRole("heading", { name: "Transfers" })).toBeVisible();
      await expectNoViolations(page, "transfers");
    });

    test("staff screens meet WCAG AA", async ({ page }) => {
      await signIn(page, ANALYST_EMAIL, DEMO_PASSWORD);
      await expect(page.getByRole("heading", { name: "Fraud queue" })).toBeVisible();
      await expect(page.getByRole("table")).toBeVisible();
      await expectNoViolations(page, "fraud queue");
      await page
        .getByRole("link", { name: /Review alert/ })
        .first()
        .click();
      await expect(page.getByRole("heading", { name: "Rule breakdown" })).toBeVisible();
      await expectNoViolations(page, "alert detail");
      await page.getByRole("button", { name: "Sign out" }).click();
      await signIn(page, ADMIN_EMAIL, DEMO_PASSWORD);
      await expect(page.getByRole("heading", { name: "Admin console" })).toBeVisible();
      await expectNoViolations(page, "admin console");
    });
  });
}
