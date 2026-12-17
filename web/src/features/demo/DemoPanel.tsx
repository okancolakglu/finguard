import { useState } from "react";

import { Button } from "@/design/Button";
import { Dialog } from "@/design/Dialog";
import { Select } from "@/design/Field";

import { demo, FORCEABLE_ERRORS, useDemoState } from "./demoStore";

const LOCATIONS = ["TR", "DE", "GB", "US", "FR", "NL", "JP"];

/** Dashed amber panel, clearly outside the product; only in VITE_DEMO_TOOLS builds. */
export function DemoPanel() {
  const state = useDemoState();
  const [open, setOpen] = useState(false);
  if (state.hidden) return null;

  return (
    <>
      <button
        type="button"
        onClick={() => {
          setOpen(true);
        }}
        className="fixed bottom-20 right-4 z-40 rounded-field border border-dashed border-hold-fg bg-hold-bg px-4 py-2 font-medium text-hold-fg shadow-card md:bottom-4"
      >
        Demo tools
      </button>
      <Dialog
        open={open}
        onClose={() => {
          setOpen(false);
        }}
        title="Demo tools"
        variant="drawer"
      >
        <div className="flex flex-col gap-6">
          <p className="text-muted">
            These controls exist only in local demo builds. All money is simulated.
          </p>

          <section className="flex flex-col gap-2">
            <h3 className="text-heading">Fraud signal: client location</h3>
            <Select
              label="Send X-Client-Location on transfers"
              value={state.location ?? ""}
              onChange={(event) => {
                demo.setLocation(event.target.value || null);
              }}
            >
              <option value="">Do not send</option>
              {LOCATIONS.map((code) => (
                <option key={code} value={code}>
                  {code}
                </option>
              ))}
            </Select>
            <p className="text-small text-muted">
              Transfers from more than 3 countries within 5 minutes trigger the multiple-locations
              rule.
            </p>
          </section>

          <section className="flex flex-col gap-2">
            <h3 className="text-heading">Force an error on the next transfer</h3>
            <Select
              label="Error"
              value={state.forcedError?.code ?? ""}
              onChange={(event) => {
                demo.forceError(
                  FORCEABLE_ERRORS.find((item) => item.code === event.target.value) ?? null,
                );
              }}
            >
              <option value="">None (send for real)</option>
              {FORCEABLE_ERRORS.map((item) => (
                <option key={item.code} value={item.code}>
                  {item.status} {item.code}
                </option>
              ))}
            </Select>
            <p className="text-small text-muted">
              The next transfer is answered locally with this error and is not sent. It shows how
              each failure and its retry advice look.
            </p>
          </section>

          <section className="flex flex-col gap-2">
            <h3 className="text-heading">Real scenarios</h3>
            <ul className="list-disc pl-5 text-small">
              <li>Under review: send more than 5,000 to an account you never paid before.</li>
              <li>Velocity: send 5 or more transfers within 5 minutes.</li>
              <li>Rate limit: more than 20 transfer requests in a minute returns 429.</li>
              <li>Four-eyes: an analyst cannot review a transfer they started.</li>
              <li>Sign-in lockout: five wrong passwords for one email.</li>
            </ul>
          </section>

          <Button
            onClick={() => {
              setOpen(false);
              demo.setHidden(true);
            }}
          >
            Hide demo tools until reload
          </Button>
        </div>
      </Dialog>
    </>
  );
}
