import { describe, expect, it } from "vitest";

import { canAccess, landingPath, navigationFor, postLoginPath } from "./roles";

describe("role routing", () => {
  it("lands each role on its own start page", () => {
    expect(landingPath("USER")).toBe("/home");
    expect(landingPath("ANALYST")).toBe("/fraud");
    expect(landingPath("ADMIN")).toBe("/admin");
  });

  it.each([
    ["USER", "customer", true],
    ["USER", "fraud", false],
    ["USER", "admin", false],
    ["ANALYST", "customer", false],
    ["ANALYST", "fraud", true],
    ["ANALYST", "admin", false],
    ["ADMIN", "fraud", true],
    ["ADMIN", "admin", true],
  ] as const)("%s may use %s: %s", (role, area, allowed) => {
    expect(canAccess(role, area)).toBe(allowed);
  });

  it("returns to the requested page only when the role may see it", () => {
    expect(postLoginPath("ANALYST", "/fraud/alerts/abc")).toBe("/fraud/alerts/abc");
    expect(postLoginPath("USER", "/admin")).toBe("/home");
    expect(postLoginPath("ADMIN", "/send")).toBe("/admin");
    expect(postLoginPath("USER", "/sendings")).toBe("/home");
    expect(postLoginPath("USER", null)).toBe("/home");
  });

  it("shows admins the analyst screens too", () => {
    expect(navigationFor("ADMIN").map((item) => item.to)).toEqual([
      "/admin",
      "/fraud",
      "/fraud/stats",
    ]);
    expect(navigationFor("USER").map((item) => item.label)).toEqual(["Home", "Transfers", "Send"]);
  });
});
