/** Inline WhatsApp mark for support links (stroke style matches vendor profile CTA). */
export function WhatsappIcon({ className }: { className?: string }) {
  return (
    <svg
      aria-hidden
      viewBox="0 0 24 24"
      className={className}
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path d="M4 20l1.3-3.9A8 8 0 1 1 8 18.7L4 20Z" />
    </svg>
  );
}
