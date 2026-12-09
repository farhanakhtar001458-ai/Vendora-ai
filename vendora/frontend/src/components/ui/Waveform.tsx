'use client';

import { cn } from '@/lib/cn';

/**
 * Animated audio waveform for the AI phone agent.
 * Bars pulse on the `wave-bar` keyframe; intensity scales with `active`.
 */
export function Waveform({
  active = true,
  bars = 28,
  className,
}: {
  active?: boolean;
  bars?: number;
  className?: string;
}) {
  return (
    <div
      className={cn('flex h-12 items-center justify-center gap-[3px]', className)}
      aria-hidden
    >
      {Array.from({ length: bars }).map((_, i) => (
        <span
          key={i}
          className={cn(
            'w-[3px] origin-center rounded-full bg-gradient-to-t from-brand/40 to-accent',
            active ? 'animate-[wave-bar_1s_ease-in-out_infinite]' : 'h-[4px] opacity-40',
          )}
          style={{
            height: active ? '100%' : '4px',
            animationDelay: `${(i % 7) * 0.09}s`,
            transform: `scaleY(${active ? 0.35 + ((i * 37) % 65) / 100 : 1})`,
          }}
        />
      ))}
    </div>
  );
}
