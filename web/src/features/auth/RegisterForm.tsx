import { useState, type FormEvent } from "react";

import { register } from "@/api/endpoints";
import { ApiError } from "@/api/errors";
import { Button } from "@/design/Button";
import { cx } from "@/design/cx";
import { ErrorAlert } from "@/design/ErrorAlert";
import { Field } from "@/design/Field";
import { useRetryCountdown } from "@/lib/useCountdown";

import { passwordChecks } from "./passwordChecks";

export function RegisterForm({ onRegistered }: { onRegistered: (email: string) => void }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const secondsLeft = useRetryCountdown(error);
  const checks = passwordChecks(password, email);
  const ready = email.includes("@") && checks.every((check) => check.met);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await register(email, password);
      onRegistered(email);
    } catch (caught) {
      setError(caught instanceof ApiError ? caught : null);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={(event) => void submit(event)} noValidate className="flex flex-col gap-4">
      <Field
        label="Email"
        type="email"
        autoComplete="email"
        value={email}
        onChange={(event) => {
          setEmail(event.target.value);
        }}
        required
      />
      <Field
        label="Password"
        type="password"
        autoComplete="new-password"
        aria-describedby="password-checklist"
        value={password}
        onChange={(event) => {
          setPassword(event.target.value);
        }}
        required
      />
      <ul id="password-checklist" aria-live="polite" className="flex flex-col gap-1 text-small">
        {checks.map((check) => (
          <li key={check.label} className={cx(check.met ? "text-ok-fg" : "text-muted")}>
            <span aria-hidden="true" className="mr-2 font-mono">
              {check.met ? "✓" : "○"}
            </span>
            {check.label}
            <span className="sr-only">{check.met ? " (met)" : " (not met)"}</span>
          </li>
        ))}
        <li className="text-muted">Common passwords are rejected by the server.</li>
      </ul>
      {error !== null && <ErrorAlert error={error} secondsLeft={secondsLeft} />}
      <Button
        type="submit"
        variant="primary"
        size="lg"
        disabled={!ready || busy || secondsLeft > 0}
      >
        {busy ? "Creating account…" : "Create account"}
      </Button>
    </form>
  );
}
