import { useEffect, useId, useRef, type ReactNode } from "react";

import { Button } from "./Button";
import { cx } from "./cx";

/**
 * Modal dialog or side drawer on the native <dialog>: showModal() traps focus, makes the
 * page inert and closes on Escape. Focus returns to the element that opened it.
 */
export function Dialog({
  open,
  onClose,
  title,
  children,
  variant = "modal",
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  children: ReactNode;
  variant?: "modal" | "drawer";
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const opener = useRef<Element | null>(null);

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) {
      opener.current = document.activeElement;
      if (typeof dialog.showModal === "function") dialog.showModal();
      else dialog.setAttribute("open", "");
    } else if (!open && dialog.open) {
      if (typeof dialog.close === "function") dialog.close();
      else dialog.removeAttribute("open");
    }
  }, [open]);

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    const handleClose = () => {
      if (opener.current instanceof HTMLElement) opener.current.focus();
      onClose();
    };
    dialog.addEventListener("close", handleClose);
    return () => {
      dialog.removeEventListener("close", handleClose);
    };
  }, [onClose]);

  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      className={cx(
        "bg-surface p-0 text-ink shadow-card backdrop:backdrop-blur-[1px]",
        variant === "modal"
          ? "w-[min(92vw,480px)] rounded-card border border-line"
          : "m-0 ml-auto h-full max-h-none w-[min(100vw,440px)] border-l border-line",
      )}
    >
      {open && (
        <div className="flex h-full flex-col">
          <div className="flex items-center justify-between gap-3 border-b border-line px-5 py-4">
            <h2 id={titleId} className="text-heading">
              {title}
            </h2>
            <Button size="sm" variant="ghost" onClick={onClose} aria-label="Close">
              ✕
            </Button>
          </div>
          <div className="flex-1 overflow-y-auto p-5">{children}</div>
        </div>
      )}
    </dialog>
  );
}
