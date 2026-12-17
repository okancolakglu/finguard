import Big from "big.js";
import { describe, expect, it } from "vitest";

import { checkAmount, compareMoney, exceeds, formatMoney, isZero } from "./money";

describe("formatMoney", () => {
  it.each([
    ["13850", "13,850.0000"],
    ["13850.5", "13,850.5000"],
    ["0.0001", "0.0001"],
    ["1234567890123.4567", "1,234,567,890,123.4567"],
    ["-125.5", "-125.5000"],
    ["999", "999.0000"],
  ])("formats %s as %s", (input, expected) => {
    expect(formatMoney(input)).toBe(expected);
  });

  it("keeps digits a float would lose", () => {
    expect(formatMoney("900719925474099.9999")).toBe("900,719,925,474,099.9999");
  });
});

describe("checkAmount", () => {
  it("accepts what the API accepts", () => {
    expect(checkAmount(" 125.50 ")).toEqual({ ok: true, value: "125.50" });
    expect(checkAmount("999999999999999.9999")).toEqual({
      ok: true,
      value: "999999999999999.9999",
    });
  });

  it.each([
    ["", "empty"],
    ["abc", "format"],
    ["1,000", "format"],
    ["-5", "format"],
    ["1e3", "format"],
    ["1.23456", "precision"],
    ["0", "zero"],
    ["0.0000", "zero"],
    ["1234567890123456", "format"],
  ])("rejects %j as %s", (input, problem) => {
    expect(checkAmount(input)).toEqual({ ok: false, problem });
  });
});

describe("comparisons", () => {
  it("compares decimal strings exactly", () => {
    expect(compareMoney("0.3", "0.1")).toBe(1);
    expect(compareMoney("100.0000", "100")).toBe(0);
    expect(exceeds("13850.0001", "13850.0000")).toBe(true);
    expect(exceeds("13850.0000", "13850.0000")).toBe(false);
    expect(isZero("0.0000")).toBe(true);
  });

  it("refuses JavaScript numbers", () => {
    expect(() => new Big(0.1 as unknown as string)).toThrow();
  });
});
