/** "6aba2f5e-....-....-....-4f0c2b1d4bca" -> "6aba2f5e…4bca" */
export function shortId(id: string): string {
  return id.length > 13 ? `${id.slice(0, 8)}…${id.slice(-4)}` : id;
}

function pad(value: number): string {
  return String(value).padStart(2, "0");
}

/** Local time as "2026-12-09 19:41". */
export function formatDateTime(iso: string): string {
  const date = new Date(iso);
  return (
    `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ` +
    `${pad(date.getHours())}:${pad(date.getMinutes())}`
  );
}

export function relativeTime(iso: string, now: number = Date.now()): string {
  const seconds = Math.max(0, Math.round((now - new Date(iso).getTime()) / 1000));
  if (seconds < 60) return "just now";
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours} h ago`;
  return `${Math.floor(hours / 24)} d ago`;
}

/** "ada.lovelace@example.com" -> "Ada.lovelace": a greeting, not an identity. */
export function displayName(email: string): string {
  const name = email.split("@", 1)[0] ?? email;
  return name.charAt(0).toUpperCase() + name.slice(1);
}

export function greeting(hour: number = new Date().getHours()): string {
  if (hour < 12) return "Good morning";
  if (hour < 18) return "Good afternoon";
  return "Good evening";
}
