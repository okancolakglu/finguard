import { useState } from "react";

import { Button } from "@/design/Button";
import { cx } from "@/design/cx";
import { Dialog } from "@/design/Dialog";
import { Logo } from "@/routes/Logo";
import { useTheme } from "@/lib/theme";

import { useAuth } from "./AuthProvider";
import { LoginForm } from "./LoginForm";
import { RegisterForm } from "./RegisterForm";

const PILLARS = [
  ["Idempotent", "Retry any request with the same key. The money moves exactly once."],
  ["Held, not lost", "Risky transfers reserve funds until an analyst approves or rejects."],
  ["Provable", "Credits minus debits equal every balance. Checked on demand."],
] as const;

export function Landing() {
  const [tab, setTab] = useState<"signin" | "register">("signin");
  const [registeredEmail, setRegisteredEmail] = useState<string | null>(null);
  const [theme, toggleTheme] = useTheme();
  const { state, dismissEnded } = useAuth();
  const expired = state.status === "anonymous" && state.ended === "expired";

  return (
    <main className="mx-auto grid max-w-6xl gap-10 px-5 py-10 lg:grid-cols-[1.15fr_0.85fr] lg:py-12">
      <section aria-labelledby="pitch" className="min-w-0">
        <div className="mb-8 flex items-center justify-between">
          <span className="flex items-center gap-3 text-[17px] font-semibold">
            <Logo className="h-8 w-8 text-ink" />
            FinGuard
          </span>
          <Button size="sm" onClick={toggleTheme}>
            {theme === "dark" ? "Light theme" : "Dark theme"}
          </Button>
        </div>
        <h1 id="pitch" className="text-[28px] font-semibold leading-tight lg:text-display">
          Money moves once. Suspicious money waits for a human.
        </h1>
        <p className="mt-4 text-[16px] leading-relaxed text-muted">
          A payment engine with an idempotent transfer API, a double-entry ledger that always
          reconciles, and a real-time fraud engine that holds funds for analyst review.
        </p>
        <ul className="mt-6 grid gap-4 sm:grid-cols-3">
          {PILLARS.map(([title, text]) => (
            <li key={title} className="rounded-card border border-line bg-surface p-4 shadow-card">
              <p className="text-heading">{title}</p>
              <p className="mt-2 text-small text-muted">{text}</p>
            </li>
          ))}
        </ul>
        {/* It scrolls sideways on narrow screens, so keyboards must be able to reach it. */}
        {/* eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex */}
        <pre
          tabIndex={0}
          aria-label="Example: the same request twice"
          className="mt-6 overflow-x-auto rounded-card bg-code-bg p-5 font-mono text-small leading-6 text-code-ink"
        >
          <span className="text-[#a0aabb]">{"// the same key, twice\n"}</span>
          {"POST /transfers  "}
          <span className="text-[#f5bc52]">Idempotency-Key: k_7f3a</span>
          {"  → 201 "}
          <span className="text-[#62d6a0]">COMPLETED</span>
          {"\nPOST /transfers  "}
          <span className="text-[#f5bc52]">Idempotency-Key: k_7f3a</span>
          {"  → 201 Idempotent-Replayed: true\n"}
          <span className="text-[#a0aabb]">{"// the ledger proves it\n"}</span>
          {"Σ credits − Σ debits = balance   "}
          <span className="text-[#62d6a0]">✓ 0 discrepancies</span>
        </pre>
      </section>

      <section
        aria-label="Sign in or create an account"
        className="h-fit rounded-card border border-line bg-surface p-5 shadow-card"
      >
        <div
          role="tablist"
          aria-label="Account access"
          className="mb-5 inline-flex rounded-field border border-line p-0.5"
        >
          {(
            [
              ["signin", "Sign in"],
              ["register", "Create account"],
            ] as const
          ).map(([id, label]) => (
            <button
              key={id}
              type="button"
              role="tab"
              id={`tab-${id}`}
              aria-selected={tab === id}
              aria-controls={`panel-${id}`}
              onClick={() => {
                setTab(id);
              }}
              className={cx(
                "h-9 rounded-[8px] px-3 font-medium",
                tab === id ? "bg-ink text-bg" : "text-ink hover:bg-surface2",
              )}
            >
              {label}
            </button>
          ))}
        </div>

        <div role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`}>
          {tab === "signin" ? (
            <LoginForm initialEmail={registeredEmail ?? ""} />
          ) : (
            <RegisterForm
              onRegistered={(email) => {
                setRegisteredEmail(email);
                setTab("signin");
              }}
            />
          )}
        </div>
      </section>

      <Dialog open={expired} onClose={dismissEnded} title="Session expired">
        <p>Your session ended, so you were signed out. Nothing was sent.</p>
        <p className="mt-2 text-muted">Sign in again to continue.</p>
        <div className="mt-5 flex justify-end">
          <Button variant="primary" onClick={dismissEnded}>
            Sign in again
          </Button>
        </div>
      </Dialog>
    </main>
  );
}
