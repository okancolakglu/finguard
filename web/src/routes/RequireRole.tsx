import type { ReactNode } from "react";
import { Link, Navigate, useLocation } from "react-router-dom";

import { useAuth } from "@/features/auth/AuthProvider";
import { Skeleton } from "@/design/misc";

import { canAccess, landingPath, type Area } from "./roles";

export function RequireRole({ area, children }: { area: Area; children: ReactNode }) {
  const { state } = useAuth();
  const location = useLocation();

  if (state.status === "loading") {
    return (
      <div className="p-8">
        <Skeleton label="Restoring your session" />
      </div>
    );
  }
  if (state.status === "anonymous") {
    return <Navigate to="/" replace state={{ from: location.pathname }} />;
  }
  if (!canAccess(state.user.role, area)) {
    return (
      <main className="mx-auto max-w-lg p-8 text-center">
        <h1 className="text-title">Not available for your role</h1>
        <p className="mt-2 text-muted">
          You are signed in as {state.user.role}. This page belongs to another role.
        </p>
        <Link className="mt-4 inline-block text-accent underline" to={landingPath(state.user.role)}>
          Go to your start page
        </Link>
      </main>
    );
  }
  return children;
}
