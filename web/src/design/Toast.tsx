import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";

const ToastContext = createContext<(message: string) => void>(() => undefined);

export function useToast() {
  return useContext(ToastContext);
}

export function ToastProvider({ children }: { children: ReactNode }) {
  const [message, setMessage] = useState<{ text: string; at: number } | null>(null);
  const show = useCallback((text: string) => {
    setMessage({ text, at: Date.now() });
  }, []);

  useEffect(() => {
    if (message === null) return;
    const timer = window.setTimeout(() => {
      setMessage(null);
    }, 2500);
    return () => {
      window.clearTimeout(timer);
    };
  }, [message]);

  return (
    <ToastContext.Provider value={show}>
      {children}
      <div
        aria-live="polite"
        role="status"
        className="pointer-events-none fixed inset-x-0 bottom-20 z-50 flex justify-center md:bottom-6"
      >
        {message !== null && (
          <span className="rounded-field bg-side px-4 py-2 text-small font-semibold text-side-ink shadow-card">
            {message.text}
          </span>
        )}
      </div>
    </ToastContext.Provider>
  );
}
