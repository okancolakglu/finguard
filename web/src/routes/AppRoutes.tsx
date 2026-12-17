import { lazy, Suspense } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";

import { AccountDetail } from "@/features/accounts/AccountDetail";
import { Dashboard } from "@/features/accounts/Dashboard";
import { AdminConsole } from "@/features/admin/AdminConsole";
import { Skeleton } from "@/design/misc";
import { useAuth } from "@/features/auth/AuthProvider";
import { Landing } from "@/features/auth/Landing";
import { AlertDetail } from "@/features/fraud/AlertDetail";
import { AlertQueue } from "@/features/fraud/AlertQueue";
import { TransfersPage } from "@/features/transfers/TransfersPage";
import { TransferWizard } from "@/features/transfers/TransferWizard";

import { AppLayout } from "./AppLayout";
import { RequireRole } from "./RequireRole";
import { postLoginPath, type Area } from "./roles";

// Charts are the heaviest dependency: load them only with the stats page.
const FraudStats = lazy(async () => ({
  default: (await import("@/features/fraud/FraudStats")).FraudStats,
}));

function guarded(area: Area, element: React.ReactNode) {
  return (
    <RequireRole area={area}>
      <Suspense fallback={<Skeleton label="Loading page" />}>{element}</Suspense>
    </RequireRole>
  );
}

function Home() {
  const { state } = useAuth();
  const location = useLocation();
  if (state.status === "authenticated") {
    const from = (location.state as { from?: string } | null)?.from;
    return <Navigate to={postLoginPath(state.user.role, from)} replace />;
  }
  return <Landing />;
}

function NotFound() {
  return (
    <div className="mx-auto max-w-lg p-8 text-center">
      <h1 className="text-title">Page not found</h1>
      <a className="mt-4 inline-block text-accent underline" href="/">
        Back to the start
      </a>
    </div>
  );
}

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/" element={<Home />} />
      <Route element={<AuthenticatedShell />}>
        <Route path="/home" element={guarded("customer", <Dashboard />)} />
        <Route path="/accounts/:accountId" element={guarded("customer", <AccountDetail />)} />
        <Route path="/transfers" element={guarded("customer", <TransfersPage />)} />
        <Route path="/send" element={guarded("customer", <TransferWizard />)} />
        <Route path="/fraud" element={guarded("fraud", <AlertQueue />)} />
        <Route path="/fraud/alerts/:alertId" element={guarded("fraud", <AlertDetail />)} />
        <Route path="/fraud/stats" element={guarded("fraud", <FraudStats />)} />
        <Route path="/admin" element={guarded("admin", <AdminConsole />)} />
      </Route>
      <Route path="*" element={<NotFound />} />
    </Routes>
  );
}

/** The layout needs a user; anonymous visitors are sent to the landing page first. */
function AuthenticatedShell() {
  const { state } = useAuth();
  const location = useLocation();
  if (state.status === "anonymous") {
    return <Navigate to="/" replace state={{ from: location.pathname }} />;
  }
  if (state.status === "loading") {
    return (
      <div className="p-8">
        <Skeleton label="Restoring your session" />
      </div>
    );
  }
  return <AppLayout />;
}
