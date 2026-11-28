import { cn } from '@/lib/cn';

/** Vendora mark + wordmark. The mark is a minimal "V" ledger glyph. */
export function BrandMark({ size = 28, className }: { size?: number; className?: string }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 32 32"
      role="img"
      aria-label="Vendora"
      className={cn('shrink-0', className)}
    >
      <rect width="32" height="32" rx="9" fill="#0F172A" />
      <path d="M9 10.5h4.2l2.9 8.1 2.9-8.1H23L17.9 24h-3.8L9 10.5Z" fill="#FFFFFF" />
      <circle cx="23.6" cy="9.6" r="2" fill="#2563EB" />
    </svg>
  );
}

export function BrandWordmark({
  className,
  invert = false,
}: {
  className?: string;
  invert?: boolean;
}) {
  return (
    <span className={cn('flex items-center gap-2', className)}>
      <BrandMark />
      <span
        className={cn(
          'text-[15px] font-semibold tracking-tight',
          invert ? 'text-white' : 'text-ink',
        )}
      >
        Vendora
      </span>
    </span>
  );
}
