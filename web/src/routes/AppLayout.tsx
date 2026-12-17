import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";

import { getMe } from "@/api/endpoints";
import { queryKeys } from "@/api/queryKeys";
import { Button } from "@/design/Button";
import { cx } from "@/design/cx";
import { useAuth, useUser } from "@/features/auth/AuthProvider";
import { useTheme } from "@/lib/theme";

import { Logo } from "./Logo";
import { navigationFor } from "./roles";

export function AppLayout() {
  const user = useUser();
  const { signOut, updateUser } = useAuth();
  const [theme, toggleTheme] = useTheme();
  const nav = navigationFor(user.role);
  const location = useLocation();
  const main = useRef<HTMLElement>(null);

  // The role is re-read on focus: an admin may have changed it meanwhile.
  const me = useQuery({ queryKey: queryKeys.me, queryFn: ({ signal }) => getMe(signal) });
  useEffect(() => {
    if (me.data && (me.data.role !== user.role || me.data.is_active !== user.is_active)) {
      updateUser(me.data);
    }
  }, [me.data, user, updateUser]);

  // Move focus to the new page's content after navigation (screen readers announce it).
  useEffect(() => {
    main.current?.focus();
  }, [location.pathname]);

  const showSidebar = user.role !== "USER";

  return (
    <div className="flex min-h-[calc(100vh-32px)]">
      <aside
        className={cx(
          "sticky top-8 hidden h-[calc(100vh-32px)] shrink-0 flex-col bg-side text-side-ink md:flex",
          showSidebar ? "md:w-16 lg:w-56" : "md:w-16",
        )}
        aria-label="Primary"
      >
        <div className="flex h-16 items-center gap-3 px-5">
          <Logo className="h-7 w-7" />
          <span
            className={cx("text-[17px] font-semibold", showSidebar ? "hidden lg:inline" : "hidden")}
          >
            FinGuard
          </span>
        </div>
        <p
          className={cx(
            "px-5 pb-2 pt-4 text-small uppercase tracking-wide text-side-muted",
            showSidebar ? "hidden lg:block" : "hidden",
          )}
        >
          {user.role}
        </p>
        <nav className="flex flex-col gap-1 px-2">
          {nav.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end
              className={({ isActive }) =>
                cx(
                  "flex h-10 items-center gap-3 rounded-nav px-3 font-medium",
                  isActive ? "bg-white/10 text-side-ink" : "text-side-muted hover:text-side-ink",
                )
              }
            >
              <span aria-hidden="true" className="w-4 text-center font-mono">
                {item.glyph}
              </span>
              <span className={cx(showSidebar ? "sr-only lg:not-sr-only" : "sr-only")}>
                {item.label}
              </span>
            </NavLink>
          ))}
        </nav>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-8 z-20 flex h-16 items-center justify-between gap-3 border-b border-line bg-surface px-4 md:px-6">
          <span className="font-semibold">{user.role}</span>
          <div className="flex items-center gap-2">
            <span className="hidden font-mono text-small text-muted sm:inline">{user.email}</span>
            <Button size="sm" onClick={toggleTheme}>
              {theme === "dark" ? "Light theme" : "Dark theme"}
            </Button>
            <Button size="sm" onClick={() => void signOut()}>
              Sign out
            </Button>
          </div>
        </header>

        <main
          ref={main}
          tabIndex={-1}
          className="flex-1 px-4 pb-28 pt-6 outline-none md:px-6 md:pb-10"
        >
          <Outlet />
        </main>
      </div>

      <nav
        aria-label="Primary"
        className="fixed inset-x-0 bottom-0 z-30 flex border-t border-line bg-surface md:hidden"
      >
        {nav.map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            end
            className={({ isActive }) =>
              cx(
                "flex h-16 flex-1 flex-col items-center justify-center gap-0.5 text-small",
                isActive ? "font-semibold text-accent" : "text-muted",
              )
            }
          >
            <span aria-hidden="true" className="font-mono">
              {item.glyph}
            </span>
            {item.label}
          </NavLink>
        ))}
      </nav>
    </div>
  );
}
