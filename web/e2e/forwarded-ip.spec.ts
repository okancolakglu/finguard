import { execFileSync } from "node:child_process";

import { expect, test } from "@playwright/test";

import { uniqueEmail } from "./support";

// Behind the web proxy the API's peer is always the proxy. These tests start throwaway
// clients with their own addresses on the compose network and check that the login
// lockout (per email and client IP) follows the real client, not the proxy, and that a
// client cannot choose its address with X-Forwarded-For.
const NETWORK = process.env.E2E_COMPOSE_NETWORK ?? "finguard_default";
const IMAGE = process.env.E2E_CLIENT_IMAGE ?? "finguard-api:local";
// Clients take fixed addresses next to the proxy's, below the dynamic range of the /24.
const PROXY_IP = process.env.WEB_PROXY_IP ?? "172.30.250.10";
const PREFIX = PROXY_IP.slice(0, PROXY_IP.lastIndexOf(".") + 1);
const CLIENT_A = process.env.E2E_CLIENT_A_IP ?? `${PREFIX}21`;
const CLIENT_B = process.env.E2E_CLIENT_B_IP ?? `${PREFIX}22`;

// Signs in `attempts` times with a wrong password and prints the status codes as JSON.
const CLIENT = `
import json, sys, urllib.error, urllib.request
url, email, attempts, spoof = sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4]
body = json.dumps({"email": email, "password": "not the password"}).encode()
headers = {"Content-Type": "application/json"}
if spoof:
    headers["X-Forwarded-For"] = spoof
codes = []
for _ in range(attempts):
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        codes.append(urllib.request.urlopen(request, timeout=10).status)
    except urllib.error.HTTPError as error:
        codes.append(error.code)
print(json.dumps(codes))
`;

function failedLogins(ip: string, email: string, attempts: number, spoof = ""): number[] {
  const output = execFileSync(
    "docker",
    [
      "run",
      "--rm",
      "--network",
      NETWORK,
      "--ip",
      ip,
      "--entrypoint",
      "python",
      IMAGE,
      "-c",
      CLIENT,
      "http://web:8080/api/v1/auth/login",
      email,
      String(attempts),
      spoof,
    ],
    { encoding: "utf8", timeout: 60_000 },
  );
  return JSON.parse(output.trim().split("\n").pop() ?? "[]") as number[];
}

test.describe("per-client limits behind the proxy", () => {
  test.skip(() => {
    try {
      execFileSync("docker", ["network", "inspect", NETWORK], { stdio: "ignore" });
      return false;
    } catch {
      return true;
    }
  }, `needs Docker and the ${NETWORK} network`);

  test("two clients are locked out independently", () => {
    const email = uniqueEmail("lockout");

    const first = failedLogins(CLIENT_A, email, 6);
    expect(first.slice(0, 5)).toEqual([401, 401, 401, 401, 401]);
    expect(first.at(-1)).toBe(429);

    // Same email, another client: its own counter, not locked.
    expect(failedLogins(CLIENT_B, email, 1)).toEqual([401]);
  });

  test("a client cannot borrow another address with X-Forwarded-For", async ({ request }) => {
    const email = uniqueEmail("spoof");
    expect(failedLogins(CLIENT_A, email, 6).at(-1)).toBe(429);

    // Client B claims to be the locked client A: the proxy replaces the header.
    expect(failedLogins(CLIENT_B, email, 1, CLIENT_A)).toEqual([401]);

    // A caller of the API port itself is not a trusted proxy: the header is ignored.
    const direct = await request.post("http://127.0.0.1:8000/api/v1/auth/login", {
      headers: { "X-Forwarded-For": CLIENT_A },
      data: { email, password: "not the password" },
    });
    expect(direct.status()).toBe(401);
  });
});
