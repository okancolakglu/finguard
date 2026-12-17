import { PageHeader } from "@/design/misc";

import { AccountLookup } from "./AccountLookup";
import { Deposit } from "./Deposit";
import { LedgerIntegrity } from "./LedgerIntegrity";
import { RoleChange } from "./RoleChange";
import { SystemHealth } from "./SystemHealth";

export function AdminConsole() {
  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader title="Admin console" />
      <div className="grid gap-4 lg:grid-cols-2">
        <LedgerIntegrity />
        <SystemHealth />
        <Deposit />
        <div className="flex flex-col gap-4">
          <AccountLookup />
          <RoleChange />
        </div>
      </div>
    </div>
  );
}
