import { useState, type FormEvent } from "react";

import { ApiError } from "@/api/errors";
import { Button } from "@/design/Button";
import { ErrorAlert } from "@/design/ErrorAlert";
import { Field } from "@/design/Field";
import { DEMO_ACCOUNTS, DEMO_PASSWORD } from "@/features/demo/demoAccounts";
import { DEMO_TOOLS } from "@/features/demo/demoStore";
import { useRetryCountdown } from "@/lib/useCountdown";

import { useAuth } from "./AuthProvider";

export function LoginForm({ initialEmail }: { initialEmail: string }) {
  const { signIn } = useAuth();
  const [email, setEmail] = useState(initialEmail);
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const secondsLeft = useRetryCountdown(error);
  const locked = secondsLeft > 0;

  async function attempt(withEmail: string, withPassword: string) {
    setBusy(true);
    setError(null);
    try {
      await signIn(withEmail, withPassword);
    } catch (caught) {
      setError(caught instanceof ApiError ? caught : null);
      setBusy(false);
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    void attempt(email, password);
  }

  return (
    <form onSubmit={submit} noValidate className="flex flex-col gap-4">
      {initialEmail !== "" && (
        <p role="status" className="rounded-alert bg-ok-bg p-3 text-ok-fg">
          Account created. Sign in to continue.
        </p>
      )}
      <Field
        label="Email"
        type="email"
        autoComplete="username"
        placeholder="ada@example.com"
        value={email}
        onChange={(event) => {
          setEmail(event.target.value);
        }}
        required
      />
      <Field
        label="Password"
        type="password"
        autoComplete="current-password"
        value={password}
        onChange={(event) => {
          setPassword(event.target.value);
        }}
        hint="Five failed attempts lock sign-in for this email for a while."
        required
      />
      {error !== null && <ErrorAlert error={error} secondsLeft={secondsLeft} />}
      <Button
        type="submit"
        variant="primary"
        size="lg"
        disabled={busy || locked || !email || !password}
      >
        {locked ? `Try again in ${secondsLeft} s` : busy ? "Signing in…" : "Sign in"}
      </Button>

      {DEMO_TOOLS && (
        <div className="border-t border-line pt-4">
          <p className="mb-3 text-muted">Demo: sign in as a seeded account.</p>
          <div className="flex flex-wrap gap-2">
            {DEMO_ACCOUNTS.map((account) => (
              <Button
                key={account.email}
                disabled={busy || locked}
                onClick={() => {
                  setEmail(account.email);
                  setPassword(DEMO_PASSWORD);
                  void attempt(account.email, DEMO_PASSWORD);
                }}
              >
                {account.label}
              </Button>
            ))}
          </div>
        </div>
      )}
    </form>
  );
}
