'use client';

import * as React from 'react';
import { AlertTriangle, ChevronRight, Inbox, Loader2, X } from 'lucide-react';
import { cn } from '@/lib/cn';

/* -------------------------------------------------------------------------- */
/* Buttons                                                                    */
/* -------------------------------------------------------------------------- */

type ButtonVariant = 'primary' | 'secondary' | 'ghost' | 'danger';

const BUTTON_CLASSES: Record<ButtonVariant, string> = {
  primary: 'vnd-btn-primary',
  secondary: 'vnd-btn-secondary',
  ghost: 'vnd-btn-ghost',
  danger: 'vnd-btn-danger',
};

export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  loading?: boolean;
  icon?: React.ElementType;
}

export function Button({
  variant = 'primary',
  loading = false,
  icon: Icon,
  className,
  children,
  disabled,
  ...props
}: ButtonProps) {
  return (
    <button
      {...props}
      disabled={disabled || loading}
      className={cn(BUTTON_CLASSES[variant], className)}
      aria-busy={loading || undefined}
    >
      {loading ? (
        <Loader2 size={14} className="animate-spin" aria-hidden />
      ) : Icon ? (
        <Icon size={15} aria-hidden />
      ) : null}
      {children}
    </button>
  );
}

/* -------------------------------------------------------------------------- */
/* Page header                                                                */
/* -------------------------------------------------------------------------- */

export function PageHeader({
  title,
  description,
  actions,
  eyebrow,
}: {
  title: string;
  description?: string;
  actions?: React.ReactNode;
  eyebrow?: string;
}) {
  return (
    <div className="mb-6 flex flex-wrap items-start justify-between gap-4">
      <div>
        {eyebrow ? <p className="vnd-label mb-1">{eyebrow}</p> : null}
        <h1 className="vnd-page-title">{title}</h1>
        {description ? (
          <p className="mt-1 max-w-2xl text-[13px] leading-6 text-ink-secondary">{description}</p>
        ) : null}
      </div>
      {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* KPI strip                                                                  */
/* -------------------------------------------------------------------------- */

export function KpiHeader({
  items,
}: {
  items: Array<{ label: string; value: string; tone?: 'neutral' | 'success' | 'warning' | 'danger' }>;
}) {
  return (
    <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
      {items.map((item) => (
        <div key={item.label} className="vnd-card-padded">
          <p className="vnd-label">{item.label}</p>
          <p
            className={cn(
              'vnd-num mt-2 text-[20px] font-semibold leading-7 tracking-tight',
              item.tone === 'warning'
                ? 'text-warning'
                : item.tone === 'success'
                  ? 'text-success'
                  : item.tone === 'danger'
                    ? 'text-danger'
                    : 'text-ink',
            )}
          >
            {item.value}
          </p>
        </div>
      ))}
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* Status pill                                                                */
/* -------------------------------------------------------------------------- */

export function StatusPill({
  label,
  tone = 'neutral',
  className,
}: {
  label: string;
  tone?: 'neutral' | 'accent' | 'success' | 'warning' | 'danger';
  className?: string;
}) {
  const classes = {
    neutral: 'vnd-pill-neutral',
    accent: 'vnd-pill-accent',
    success: 'vnd-pill-success',
    warning: 'vnd-pill-warning',
    danger: 'vnd-pill-danger',
  } as const;
  return <span className={cn(classes[tone], className)}>{label}</span>;
}

/* -------------------------------------------------------------------------- */
/* Skeletons                                                                  */
/* -------------------------------------------------------------------------- */

export function Skeleton({ className }: { className?: string }) {
  return <div className={cn('vnd-skeleton h-4 w-full', className)} aria-hidden />;
}

export function TableSkeleton({ rows = 6, columns = 5 }: { rows?: number; columns?: number }) {
  return (
    <div className="vnd-card overflow-hidden" aria-busy="true" aria-label="Loading data">
      <div className="border-b border-border bg-canvas px-4 py-2.5">
        <Skeleton className="h-3 w-32" />
      </div>
      <div className="divide-y divide-border">
        {Array.from({ length: rows }).map((_, rowIndex) => (
          <div key={rowIndex} className="flex items-center gap-4 px-4 py-3.5">
            {Array.from({ length: columns }).map((__, columnIndex) => (
              <Skeleton
                key={columnIndex}
                className={cn('h-3.5', columnIndex === 0 ? 'w-40' : 'w-24', columnIndex > 2 && 'ml-auto')}
              />
            ))}
          </div>
        ))}
      </div>
    </div>
  );
}

export function CardSkeleton({ count = 4 }: { count?: number }) {
  return (
    <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4" aria-busy="true">
      {Array.from({ length: count }).map((_, index) => (
        <div key={index} className="vnd-card-padded">
          <Skeleton className="h-3 w-24" />
          <Skeleton className="mt-4 h-7 w-32" />
          <Skeleton className="mt-3 h-3 w-20" />
        </div>
      ))}
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* Empty / error states                                                       */
/* -------------------------------------------------------------------------- */

export function EmptyState({
  icon: Icon = Inbox,
  title,
  description,
  action,
}: {
  icon?: React.ElementType;
  title: string;
  description?: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center rounded-card border border-dashed border-border bg-surface px-6 py-14 text-center">
      <span className="mb-3 flex h-10 w-10 items-center justify-center rounded-full border border-border bg-canvas text-ink-muted">
        <Icon size={18} aria-hidden />
      </span>
      <h3 className="text-card-title">{title}</h3>
      {description ? (
        <p className="mt-1 max-w-sm text-[13px] leading-6 text-ink-secondary">{description}</p>
      ) : null}
      {action ? <div className="mt-4">{action}</div> : null}
    </div>
  );
}

export function ErrorBanner({
  message,
  onRetry,
  code,
}: {
  message: string;
  onRetry?: () => void;
  code?: string;
}) {
  return (
    <div
      role="alert"
      className="mb-4 flex flex-wrap items-center gap-3 rounded-card border border-danger-border bg-danger-soft px-4 py-3"
    >
      <AlertTriangle size={16} className="shrink-0 text-danger" aria-hidden />
      <div className="flex-1">
        <p className="text-[13px] font-medium text-danger">{message}</p>
        {code ? <p className="vnd-num text-[11px] text-danger/70">{code}</p> : null}
      </div>
      {onRetry ? (
        <Button variant="secondary" onClick={onRetry} className="h-8 border-danger-border text-danger">
          Retry
        </Button>
      ) : null}
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* Modal & slide-over drawer                                                  */
/* -------------------------------------------------------------------------- */

function useEscape(active: boolean, onClose: () => void) {
  React.useEffect(() => {
    if (!active) return;
    const handler = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', handler);
    document.body.style.overflow = 'hidden';
    return () => {
      window.removeEventListener('keydown', handler);
      document.body.style.overflow = '';
    };
  }, [active, onClose]);
}

export function Modal({
  open,
  onClose,
  title,
  description,
  children,
  footer,
  width = 'max-w-lg',
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  description?: string;
  children: React.ReactNode;
  footer?: React.ReactNode;
  width?: string;
}) {
  useEscape(open, onClose);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-ink/25 p-4 py-10 animate-fade-in">
      <div
        role="dialog"
        aria-modal="true"
        aria-label={title}
        className={cn('w-full rounded-card border border-border bg-surface shadow-popover', width)}
      >
        <div className="flex items-start justify-between border-b border-border px-5 py-4">
          <div>
            <h2 className="text-card-title">{title}</h2>
            {description ? <p className="mt-0.5 text-[12px] text-ink-secondary">{description}</p> : null}
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded p-1 text-ink-muted hover:bg-canvas hover:text-ink"
            aria-label="Close dialog"
          >
            <X size={16} />
          </button>
        </div>
        <div className="px-5 py-4">{children}</div>
        {footer ? (
          <div className="flex items-center justify-end gap-2 border-t border-border px-5 py-3">{footer}</div>
        ) : null}
      </div>
    </div>
  );
}

export function SlideOver({
  open,
  onClose,
  title,
  description,
  children,
  footer,
  width = 'max-w-xl',
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  description?: string;
  children: React.ReactNode;
  footer?: React.ReactNode;
  width?: string;
}) {
  useEscape(open, onClose);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-ink/25 animate-fade-in">
      <button
        type="button"
        aria-label="Close panel"
        className="flex-1 cursor-default"
        onClick={onClose}
        tabIndex={-1}
      />
      <aside
        role="dialog"
        aria-modal="true"
        aria-label={title}
        className={cn(
          'flex h-full w-full flex-col border-l border-border bg-surface animate-slide-in',
          width,
        )}
      >
        <header className="flex items-start justify-between gap-3 border-b border-border px-5 py-4">
          <div>
            <h2 className="text-card-title">{title}</h2>
            {description ? <p className="mt-0.5 text-[12px] text-ink-secondary">{description}</p> : null}
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded p-1 text-ink-muted hover:bg-canvas hover:text-ink"
            aria-label="Close panel"
          >
            <X size={16} />
          </button>
        </header>
        <div className="flex-1 overflow-y-auto px-5 py-4">{children}</div>
        {footer ? (
          <footer className="flex items-center justify-end gap-2 border-t border-border px-5 py-3">
            {footer}
          </footer>
        ) : null}
      </aside>
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* Form field                                                                 */
/* -------------------------------------------------------------------------- */

export function Field({
  label,
  hint,
  error,
  required,
  children,
  htmlFor,
  className,
}: {
  label: string;
  hint?: string;
  error?: string | null;
  required?: boolean;
  children: React.ReactNode;
  htmlFor?: string;
  className?: string;
}) {
  return (
    <div className={cn('space-y-1.5', className)}>
      <label htmlFor={htmlFor} className="flex items-center gap-1 text-[12px] font-medium text-ink-secondary">
        {label}
        {required ? <span className="text-danger">*</span> : null}
      </label>
      {children}
      {error ? (
        <p className="text-[11px] text-danger" role="alert">
          {error}
        </p>
      ) : hint ? (
        <p className="text-[11px] text-ink-muted">{hint}</p>
      ) : null}
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* Misc                                                                       */
/* -------------------------------------------------------------------------- */

export function Tabs<T extends string>({
  tabs,
  value,
  onChange,
}: {
  tabs: Array<{ value: T; label: string; count?: number }>;
  value: T;
  onChange: (value: T) => void;
}) {
  return (
    <div className="flex flex-wrap items-center gap-1 border-b border-border" role="tablist">
      {tabs.map((tab) => {
        const active = tab.value === value;
        return (
          <button
            key={tab.value}
            type="button"
            role="tab"
            aria-selected={active}
            onClick={() => onChange(tab.value)}
            className={cn(
              'relative -mb-px flex items-center gap-1.5 rounded-t-md px-3 py-2 text-[13px] font-medium transition-colors',
              active ? 'border-b-2 border-accent text-ink' : 'border-b-2 border-transparent text-ink-secondary hover:text-ink',
            )}
          >
            {tab.label}
            {typeof tab.count === 'number' ? (
              <span className="vnd-num rounded bg-canvas px-1.5 text-[11px] text-ink-secondary">{tab.count}</span>
            ) : null}
          </button>
        );
      })}
    </div>
  );
}

export function SectionCard({
  title,
  description,
  action,
  children,
  className,
  bodyClassName,
}: {
  title?: string;
  description?: string;
  action?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
  bodyClassName?: string;
}) {
  return (
    <section className={cn('vnd-card', className)}>
      {title ? (
        <header className="flex flex-wrap items-center justify-between gap-2 border-b border-border px-5 py-3.5">
          <div>
            <h2 className="text-card-title">{title}</h2>
            {description ? <p className="mt-0.5 text-[12px] text-ink-secondary">{description}</p> : null}
          </div>
          {action}
        </header>
      ) : null}
      <div className={cn(bodyClassName ?? 'p-5')}>{children}</div>
    </section>
  );
}

export function LinkRow({ onClick, children }: { onClick: () => void; children: React.ReactNode }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="group flex w-full items-center justify-between gap-3 px-5 py-3 text-left transition-colors hover:bg-canvas"
    >
      {children}
      <ChevronRight size={15} className="text-ink-muted transition-transform group-hover:translate-x-0.5" aria-hidden />
    </button>
  );
}

export function Spinner({ label }: { label?: string }) {
  return (
    <span className="inline-flex items-center gap-2 text-[12px] text-ink-secondary">
      <Loader2 size={14} className="animate-spin" aria-hidden />
      {label}
    </span>
  );
}
