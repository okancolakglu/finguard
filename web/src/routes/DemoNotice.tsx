/** Persistent notice on every screen: nothing here is real money. */
export function DemoNotice() {
  return (
    <div
      role="note"
      className="sticky top-0 z-40 flex h-8 items-center justify-center gap-2 border-b border-line bg-hold-bg px-3 text-small font-semibold text-hold-fg"
    >
      <span aria-hidden="true">■</span>
      Demo environment: simulated money. No real funds move.
    </div>
  );
}
