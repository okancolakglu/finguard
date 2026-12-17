import { describe, expect, it } from "vitest";

import { passwordChecks } from "./passwordChecks";

const met = (password: string, email = "ada@example.com") =>
  passwordChecks(password, email).map((check) => check.met);

describe("passwordChecks", () => {
  it("accepts a long passphrase", () => {
    expect(met("violet tram signal orchard")).toEqual([true, true, true]);
  });

  it("flags short, repetitive, sequential and email-based passwords", () => {
    expect(met("short")[0]).toBe(false);
    expect(met("aaaaaaaaaaaaaa")[1]).toBe(false);
    expect(met("abcdefghijklmn")[1]).toBe(false);
    expect(met("my name is ada lovelace")[2]).toBe(false);
  });
});
