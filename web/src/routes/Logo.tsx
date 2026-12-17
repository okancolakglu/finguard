export function Logo({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" className={className} aria-hidden="true" focusable="false">
      <path d="M16 2 4 7v8c0 7.5 5.1 13.4 12 15 6.9-1.6 12-7.5 12-15V7z" fill="currentColor" />
      <rect x="10" y="12" width="7" height="3" rx="1.5" fill="var(--bg)" />
      <rect x="13" y="17" width="9" height="3" rx="1.5" fill="var(--acc)" />
    </svg>
  );
}
