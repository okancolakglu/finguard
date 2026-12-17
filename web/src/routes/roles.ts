import type { Role } from "@/api/endpoints";

// The UI hides what a role cannot use; the API still checks every request.
export type Area = "customer" | "fraud" | "admin";

const ACCESS: Record<Area, readonly Role[]> = {
  customer: ["USER"],
  fraud: ["ANALYST", "ADMIN"],
  admin: ["ADMIN"],
};

export function canAccess(role: Role, area: Area): boolean {
  return ACCESS[area].includes(role);
}

export function landingPath(role: Role): string {
  switch (role) {
    case "ADMIN":
      return "/admin";
    case "ANALYST":
      return "/fraud";
    case "USER":
      return "/home";
  }
}

export interface NavItem {
  to: string;
  label: string;
  glyph: string;
}

const NAV: Record<Role, NavItem[]> = {
  USER: [
    { to: "/home", label: "Home", glyph: "H" },
    { to: "/transfers", label: "Transfers", glyph: "T" },
    { to: "/send", label: "Send", glyph: "→" },
  ],
  ANALYST: [
    { to: "/fraud", label: "Fraud queue", glyph: "Q" },
    { to: "/fraud/stats", label: "Fraud stats", glyph: "S" },
  ],
  ADMIN: [
    { to: "/admin", label: "Admin console", glyph: "A" },
    { to: "/fraud", label: "Fraud queue", glyph: "Q" },
    { to: "/fraud/stats", label: "Fraud stats", glyph: "S" },
  ],
};

export function navigationFor(role: Role): NavItem[] {
  return NAV[role];
}

const AREA_PREFIXES: readonly [string, Area][] = [
  ["/home", "customer"],
  ["/accounts", "customer"],
  ["/transfers", "customer"],
  ["/send", "customer"],
  ["/fraud", "fraud"],
  ["/admin", "admin"],
];

/** Where to go after sign-in: the page that asked for it if the role may see it. */
export function postLoginPath(role: Role, requested: string | null | undefined): string {
  if (requested) {
    const match = AREA_PREFIXES.find(
      ([prefix]) => requested === prefix || requested.startsWith(`${prefix}/`),
    );
    if (match && canAccess(role, match[1])) return requested;
  }
  return landingPath(role);
}
