'use client';

import * as React from 'react';
import { cn } from '@/lib/cn';

type Accent = 'brand' | 'accent' | 'success' | 'warning' | 'danger' | 'none';

interface BentoCardProps extends React.HTMLAttributes<HTMLDivElement> {
  /** Optional accent glow on the card edge. */
  accent?: Accent;
  /** Apply the subtle glass surface. */
  glass?: boolean;
  /** Lift the card on hover. */
  hover?: boolean;
  /** Render without padding (for custom layouts). */
  flush?: boolean;
}

const ACCENT_GLOW: Record<Exclude<Accent, 'none'>, string> = {
  brand: 'hover:border-brand/40',
  accent: 'hover:border-accent/40',
  success: 'hover:border-success/40',
  warning: 'hover:border-warning/40',
  danger: 'hover:border-danger/40',
};

export function BentoCard({
  accent = 'none',
  glass = false,
  hover = true,
  flush = false,
  className,
  children,
  ...props
}: BentoCardProps) {
  return (
    <div
      className={cn(
        'rounded-card border border-border bg-surface transition-all duration-200',
        hover && 'vnd-card-hover',
        glass && 'vnd-glass',
        accent !== 'none' && ACCENT_GLOW[accent],
        flush ? '' : 'p-5',
        className,
      )}
      {...props}
    >
      {children}
    </div>
  );
}

export function BentoCardHeader({
  title,
  description,
  icon: Icon,
  action,
  accent = 'none',
}: {
  title: string;
  description?: string;
  icon?: React.ElementType;
  action?: React.ReactNode;
  accent?: Accent;
}) {
  return (
    <div className="mb-4 flex items-start justify-between gap-3">
      <div className="flex items-start gap-3">
        {Icon ? (
          <span
            className={cn(
              'flex h-9 w-9 shrink-0 items-center justify-center rounded-control border',
              accent === 'brand' && 'border-brand/30 bg-brand/10 text-brand',
              accent === 'accent' && 'border-accent/30 bg-accent/10 text-accent',
              accent === 'success' && 'border-success/30 bg-success/10 text-success',
              accent === 'warning' && 'border-warning/30 bg-warning/10 text-warning',
              accent === 'danger' && 'border-danger/30 bg-danger/10 text-danger',
              accent === 'none' && 'border-border bg-surface-2 text-ink-secondary',
            )}
          >
            <Icon size={17} aria-hidden />
          </span>
        ) : null}
        <div>
          <h3 className="text-card-title">{title}</h3>
          {description ? <p className="mt-0.5 text-[12px] text-ink-muted">{description}</p> : null}
        </div>
      </div>
      {action}
    </div>
  );
}
