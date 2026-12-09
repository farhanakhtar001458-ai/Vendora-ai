import type { Config } from 'tailwindcss';

/**
 * Vendora design system — premium AI marketplace.
 *
 * Tokens are exposed as Tailwind utilities (bg-surface, text-ink, border-border…)
 * and as CSS variables (see globals.css) so any component can consume them.
 * Both light and dark themes are driven by the same variables; `darkMode:
 * 'class'` flips the variable values on `<html class="dark">`.
 *
 * Palette (Section 2 of the design spec):
 *   Primary Background  #0B0F19    Secondary Background #111827
 *   Card Background     #151D2E    Primary Accent       #6366F1
 *   Secondary Accent   #06B6D4    Success #22C55E  Warning #F59E0B  Error #EF4444
 *   Primary Text       #F9FAFB    Secondary Text       #9CA3AF
 *   Border             rgba(255,255,255,0.08)
 */
const config: Config = {
  darkMode: 'class',
  content: ['./src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        canvas: 'rgb(var(--c-canvas) / <alpha-value>)',
        surface: 'rgb(var(--c-surface) / <alpha-value>)',
        'surface-2': 'rgb(var(--c-surface-2) / <alpha-value>)',
        'surface-3': 'rgb(var(--c-surface-3) / <alpha-value>)',
        border: 'rgb(var(--c-border) / <alpha-value>)',
        ink: {
          DEFAULT: 'rgb(var(--c-ink) / <alpha-value>)',
          secondary: 'rgb(var(--c-ink-secondary) / <alpha-value>)',
          muted: 'rgb(var(--c-ink-muted) / <alpha-value>)',
        },
        brand: {
          DEFAULT: 'rgb(var(--c-brand) / <alpha-value>)',
          hover: 'rgb(var(--c-brand-hover) / <alpha-value>)',
          soft: 'rgb(var(--c-brand-soft) / <alpha-value>)',
        },
        accent: {
          DEFAULT: 'rgb(var(--c-accent) / <alpha-value>)',
          hover: 'rgb(var(--c-accent-hover) / <alpha-value>)',
          soft: 'rgb(var(--c-accent-soft) / <alpha-value>)',
        },
        success: {
          DEFAULT: 'rgb(var(--c-success) / <alpha-value>)',
          soft: 'rgb(var(--c-success-soft) / <alpha-value>)',
          border: 'rgb(var(--c-success-border) / <alpha-value>)',
        },
        warning: {
          DEFAULT: 'rgb(var(--c-warning) / <alpha-value>)',
          soft: 'rgb(var(--c-warning-soft) / <alpha-value>)',
          border: 'rgb(var(--c-warning-border) / <alpha-value>)',
        },
        danger: {
          DEFAULT: 'rgb(var(--c-danger) / <alpha-value>)',
          soft: 'rgb(var(--c-danger-soft) / <alpha-value>)',
          border: 'rgb(var(--c-danger-border) / <alpha-value>)',
        },
      },
      fontFamily: {
        sans: ['Inter Variable', 'Inter', 'ui-sans-serif', 'system-ui', 'sans-serif'],
        mono: ['JetBrains Mono Variable', 'JetBrains Mono', 'ui-monospace', 'monospace'],
      },
      fontSize: {
        'page-title': ['26px', { lineHeight: '34px', letterSpacing: '-0.025em', fontWeight: '650' }],
        'card-title': ['16px', { lineHeight: '24px', fontWeight: '600' }],
        body: ['14px', { lineHeight: '24px' }],
        label: ['11px', { lineHeight: '16px', letterSpacing: '0.08em', fontWeight: '600' }],
      },
      borderRadius: {
        card: '16px',
        control: '10px',
        pill: '9999px',
      },
      borderWidth: { hairline: '1px' },
      boxShadow: {
        card: '0 1px 2px rgba(2, 6, 23, 0.04), 0 1px 3px rgba(2, 6, 23, 0.06)',
        'card-dark': '0 1px 2px rgba(0, 0, 0, 0.3), 0 4px 16px -8px rgba(0, 0, 0, 0.4)',
        popover: '0 12px 40px -16px rgba(2, 6, 23, 0.25), 0 0 0 1px rgb(var(--c-border) / 0.5)',
        glow: '0 0 0 1px rgb(var(--c-brand) / 0.35), 0 8px 32px -8px rgb(var(--c-brand) / 0.45)',
      },
      spacing: { sidebar: '256px', topbar: '64px' },
      keyframes: {
        'fade-in': { from: { opacity: '0' }, to: { opacity: '1' } },
        'slide-in': {
          from: { transform: 'translateX(100%)' },
          to: { transform: 'translateX(0)' },
        },
        'slide-up': {
          from: { opacity: '0', transform: 'translateY(8px)' },
          to: { opacity: '1', transform: 'translateY(0)' },
        },
        shimmer: { '100%': { transform: 'translateX(100%)' } },
        'pulse-ring': {
          '0%': { transform: 'scale(0.8)', opacity: '0.7' },
          '100%': { transform: 'scale(2.2)', opacity: '0' },
        },
        'wave-bar': {
          '0%, 100%': { transform: 'scaleY(0.35)' },
          '50%': { transform: 'scaleY(1)' },
        },
        'float-slow': {
          '0%, 100%': { transform: 'translateY(0)' },
          '50%': { transform: 'translateY(-6px)' },
        },
        'gradient-pan': {
          '0%, 100%': { backgroundPosition: '0% 50%' },
          '50%': { backgroundPosition: '100% 50%' },
        },
      },
      animation: {
        'fade-in': 'fade-in 160ms ease-out',
        'slide-in': 'slide-in 240ms cubic-bezier(0.32, 0.72, 0, 1)',
        'slide-up': 'slide-up 220ms cubic-bezier(0.32, 0.72, 0, 1)',
        'pulse-ring': 'pulse-ring 1.8s cubic-bezier(0.4, 0, 0.6, 1) infinite',
        'float-slow': 'float-slow 6s ease-in-out infinite',
        'gradient-pan': 'gradient-pan 8s ease infinite',
      },
      transitionTimingFunction: { crisp: 'cubic-bezier(0.32, 0.72, 0, 1)' },
    },
  },
  plugins: [],
};

export default config;
