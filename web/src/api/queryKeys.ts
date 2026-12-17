import type { AlertFilters, TransferStatus } from "./endpoints";

export const queryKeys = {
  me: ["me"] as const,
  accounts: ["accounts"] as const,
  account: (id: string) => ["accounts", id] as const,
  ledger: (id: string) => ["accounts", id, "ledger"] as const,
  transfers: (status: TransferStatus | null) => ["transfers", status] as const,
  recentTransfers: ["transfers", "recent"] as const,
  transfer: (id: string) => ["transfer", id] as const,
  alerts: (filters: AlertFilters) => ["alerts", filters] as const,
  alert: (id: string) => ["alert", id] as const,
  fraudStats: (from: string | null) => ["fraud-stats", from] as const,
  health: ["health"] as const,
};
