import { useQueryClient } from "@tanstack/react-query";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";

import * as endpoints from "@/api/endpoints";
import type { User } from "@/api/endpoints";
import { queryKeys } from "@/api/queryKeys";
import { getRefreshToken, onSessionEnd, refreshAccessToken } from "@/api/session";

export type AuthState =
  | { status: "loading" }
  | { status: "anonymous"; ended: "expired" | null }
  | { status: "authenticated"; user: User };

interface AuthContextValue {
  state: AuthState;
  signIn: (email: string, password: string) => Promise<User>;
  signOut: () => Promise<void>;
  /** Applies a fresh /users/me answer (the role can change while signed in). */
  updateUser: (user: User) => void;
  dismissEnded: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (context === null) throw new Error("useAuth outside AuthProvider");
  return context;
}

export function useUser(): User {
  const { state } = useAuth();
  if (state.status !== "authenticated") throw new Error("useUser needs a signed-in user");
  return state.user;
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [state, setState] = useState<AuthState>(() =>
    getRefreshToken() === null ? { status: "anonymous", ended: null } : { status: "loading" },
  );

  // A failed refresh (expired, revoked or reused token) ends the session everywhere.
  useEffect(
    () =>
      onSessionEnd((reason) => {
        queryClient.clear();
        setState({ status: "anonymous", ended: reason === "expired" ? "expired" : null });
      }),
    [queryClient],
  );

  // After a reload only the refresh token survives: exchange it for a new access token.
  useEffect(() => {
    if (state.status !== "loading") return;
    let cancelled = false;
    refreshAccessToken()
      .then(() => endpoints.getMe())
      .then((user) => {
        if (!cancelled) setState({ status: "authenticated", user });
      })
      .catch(() => {
        if (!cancelled) setState({ status: "anonymous", ended: null });
      });
    return () => {
      cancelled = true;
    };
  }, [state.status]);

  const signIn = useCallback(
    async (email: string, password: string) => {
      queryClient.clear();
      await endpoints.login(email, password);
      const user = await endpoints.getMe();
      queryClient.setQueryData(queryKeys.me, user);
      setState({ status: "authenticated", user });
      return user;
    },
    [queryClient],
  );

  const signOut = useCallback(async () => {
    await endpoints.logout();
    queryClient.clear();
    setState({ status: "anonymous", ended: null });
  }, [queryClient]);

  const updateUser = useCallback((user: User) => {
    setState((current) =>
      current.status === "authenticated" ? { status: "authenticated", user } : current,
    );
  }, []);

  const dismissEnded = useCallback(() => {
    setState((current) =>
      current.status === "anonymous" ? { status: "anonymous", ended: null } : current,
    );
  }, []);

  const value = useMemo(
    () => ({ state, signIn, signOut, updateUser, dismissEnded }),
    [state, signIn, signOut, updateUser, dismissEnded],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
