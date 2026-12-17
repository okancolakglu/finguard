// Local-only demo accounts created by scripts/seed_demo.py. The password is documented
// in the README and is not a secret; it exists only in local demo databases.
export const DEMO_PASSWORD = "demo copper kite 2026";

export const DEMO_ACCOUNTS = [
  { label: "Customer", email: "ada@demo.example" },
  { label: "Fraud analyst", email: "analyst@demo.example" },
  { label: "Admin", email: "admin@demo.example" },
] as const;
