import { useToast } from "./Toast";

import { Button } from "./Button";

/** A value (id, key) with a Copy button; the toast confirms for sighted and AT users. */
export function CopyId({
  value,
  label,
  display,
}: {
  value: string;
  label: string;
  display?: string;
}) {
  const toast = useToast();

  async function copy() {
    try {
      await navigator.clipboard.writeText(value);
      toast(`Copied ${label}`);
    } catch {
      toast(`Could not copy ${label}`);
    }
  }

  return (
    <span className="inline-flex items-center gap-2">
      <code className="font-mono text-small tabular break-all">{display ?? value}</code>
      <Button size="sm" onClick={() => void copy()} aria-label={`Copy ${label}`}>
        Copy
      </Button>
    </span>
  );
}
