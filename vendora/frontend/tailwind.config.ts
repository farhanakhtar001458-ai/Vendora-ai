import type { Config } from 'tailwindcss';

/**
 * Vendora design system — single source of truth for the Section 3 palette.
 * Tokens are exposed both as Tailwind utilities (bg-surface, text-primary…)
 * and as CSS variables (see globals.css) so any component can consume them.
 */
const config: Config = {
  content: ['./src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        canvas: '#F8FAFC',
        surface: '#FFFFFF',
        border: '#E2E8F0',
        ink: {
          DEFAULT: '#0F172A',
          secondary: '#475569',
          muted: '#94A3B8',
        },
        brand: {
          DEFAULT: '#0F172A',
          hover: '#1E293B',
          soft: '#F1F5F9',
        },
        accent: {
          DEFAULT: '#2563EB',
          hover: '#1D4ED8',
          soft: '#EFF6FF',
        },
        success: { DEFAULT: '#059669', soft: '#ECFDF5', border: '#A7F3D0' },
        warning: { DEFAULT: '#D97706', soft: '#FFFBEB', border: '#FDE68A' },
        danger: { DEFAULT: '#DC2626', soft: '#FEF2F2', border: '#FECACA' },
      },
      fontFamily: {
        sans: ['Inter Variable', 'Inter', 'ui-sans-serif', 'system-ui', 'sans-serif'],
        mono: ['JetBrains Mono Variable', 'JetBrains Mono', 'ui-monospace', 'monospace'],
      },
      fontSize: {
        'page-title': ['24px', { lineHeight: '32px', letterSpacing: '-0.02em', fontWeight: '600' }],
        'card-title': ['16px', { lineHeight: '24px', fontWeight: '600' }],
        body: ['14px', { lineHeight: '24px' }],
        label: ['12px', { lineHeight: '16px', letterSpacing: '0.06em', fontWeight: '500' }],
      },
      borderRadius: {
        card: '12px',
        control: '8px',
      },
      borderWidth: { hairline: '1px' },
      boxShadow: {
        // Deliberately minimal: crisp borders instead of heavy shadows.
        drawer: '-1px 0 0 0 #E2E8F0',
        popover: '0 8px 24px -12px rgba(15, 23, 42, 0.18), 0 0 0 1px #E2E8F0',
      },
      spacing: { sidebar: '240px', topbar: '64px' },
      keyframes: {
        'fade-in': { from: { opacity: '0' }, to: { opacity: '1' } },
        'slide-in': {
          from: { transform: 'translateX(100%)' },
          to: { transform: 'translateX(0)' },
        },
        shimmer: {
          '100%': { transform: 'translateX(100%)' },
        },
      },
      animation: {
        'fade-in': 'fade-in 150ms ease-out',
        'slide-in': 'slide-in 200ms cubic-bezier(0.32, 0.72, 0, 1)',
      },
      transitionTimingFunction: { crisp: 'cubic-bezier(0.32, 0.72, 0, 1)' },
    },
  },
  plugins: [],
};

export default config;
