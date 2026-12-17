import { useSyncExternalStore } from "react";

export type Theme = "light" | "dark";
const KEY = "finguard.theme";
const listeners = new Set<() => void>();

function preferred(): Theme {
  const stored = localStorage.getItem(KEY);
  if (stored === "light" || stored === "dark") return stored;
  return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

function current(): Theme {
  return document.documentElement.dataset.theme === "dark" ? "dark" : "light";
}

export function applyTheme(theme: Theme = preferred()): Theme {
  document.documentElement.dataset.theme = theme;
  listeners.forEach((listener) => {
    listener();
  });
  return theme;
}

function toggleTheme(): void {
  const next: Theme = current() === "dark" ? "light" : "dark";
  localStorage.setItem(KEY, next);
  applyTheme(next);
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** One theme for the whole page: every component re-renders when it switches. */
export function useTheme(): [Theme, () => void] {
  return [useSyncExternalStore(subscribe, current), toggleTheme];
}
