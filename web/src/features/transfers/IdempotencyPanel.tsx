import { Badge } from "@/design/Badge";
import { Button } from "@/design/Button";
import { Card } from "@/design/Card";
import { CopyId } from "@/design/CopyId";

export function IdempotencyPanel({
  idempotencyKey,
  replays,
  failed,
  canRetry,
  waitLabel,
  sending,
  onRetry,
  onEdit,
}: {
  idempotencyKey: string;
  replays: number;
  failed: boolean;
  canRetry: boolean;
  /** Shown instead of the retry text while Retry-After counts down. */
  waitLabel: string;
  sending: boolean;
  onRetry: () => void;
  onEdit: () => void;
}) {
  return (
    <Card
      title="Idempotency"
      actions={
        replays > 0 && (
          <Badge tone="frozen" glyph="↺">
            Replayed
          </Badge>
        )
      }
    >
      <p className="flex flex-wrap items-center gap-2">
        <span className="font-mono text-small">Idempotency-Key:</span>
        <CopyId value={idempotencyKey} label="Idempotency-Key" />
      </p>
      {replays > 0 && (
        <p className="mt-3">
          Replayed {replays} time(s). The server returned the stored response with{" "}
          <code className="font-mono">Idempotent-Replayed: true</code>. No money moved again.
        </p>
      )}
      {failed && !canRetry && (
        <p className="mt-3 text-muted">Nothing was moved by this failed request.</p>
      )}
      <div className="mt-4 flex flex-wrap gap-2">
        {(!failed || canRetry) && (
          <Button
            variant={failed ? "primary" : "secondary"}
            disabled={sending || waitLabel !== ""}
            onClick={onRetry}
          >
            {sending
              ? "Sending…"
              : waitLabel || (failed ? "Retry with the same key" : "Retry (same key)")}
          </Button>
        )}
        {failed && <Button onClick={onEdit}>Edit transfer</Button>}
      </div>
      <p className="mt-3 text-small text-muted">
        Retrying never moves money twice. Editing the transfer starts a new attempt with a new key.
      </p>
    </Card>
  );
}
