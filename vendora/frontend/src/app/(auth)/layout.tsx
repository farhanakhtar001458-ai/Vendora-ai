import type { Metadata } from 'next';
import Link from 'next/link';
import { BrandMark } from '@/components/layout/Brand';

export const metadata: Metadata = {
  title: 'Sign in',
};

const HIGHLIGHTS = [
  'Dispatch one RFQ to every vendor over email and WhatsApp',
  'AI parses quotations from PDF, Excel, CSV and WhatsApp text',
  'Landed-cost comparison with weighted scoring, not just lowest price',
  'Counter-offers drafted for you — you approve every send',
];

export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex min-h-screen bg-canvas">
      {/* Brand panel */}
      <aside className="relative hidden w-[44%] max-w-[560px] flex-col justify-between bg-ink p-10 lg:flex">
        <Link href="/login" className="flex items-center gap-2.5" aria-label="Vendora">
          <BrandMark size={30} />
          <span className="text-[16px] font-semibold tracking-tight text-white">Vendora</span>
        </Link>

        <div>
          <p className="mb-4 text-[11px] font-medium uppercase tracking-[0.18em] text-slate-400">
            Autonomous procurement
          </p>
          <h2 className="max-w-sm text-[26px] font-semibold leading-9 tracking-tight text-white">
            From RFQ to GST-compliant PO in one supervised loop.
          </h2>
          <ul className="mt-8 space-y-3.5">
            {HIGHLIGHTS.map((item) => (
              <li key={item} className="flex gap-2.5 text-[13px] leading-6 text-slate-300">
                <span className="mt-2 h-1 w-1 shrink-0 rounded-full bg-accent" aria-hidden />
                {item}
              </li>
            ))}
          </ul>
        </div>

        <div className="rounded-card border border-white/10 bg-white/5 p-4">
          <p className="text-[12px] leading-6 text-slate-300">
            Every counter-offer and purchase order waits for a human. Vendora never sends a binding
            commitment on its own.
          </p>
        </div>
      </aside>

      {/* Form panel */}
      <main className="flex flex-1 flex-col">
        <div className="flex items-center gap-2 px-6 py-5 lg:hidden">
          <BrandMark size={26} />
          <span className="text-[15px] font-semibold tracking-tight">Vendora</span>
        </div>
        <div className="flex flex-1 items-center justify-center px-6 py-8">
          <div className="w-full max-w-[400px]">{children}</div>
        </div>
        <footer className="px-6 py-5 text-center text-[11px] text-ink-muted">
          © {new Date().getFullYear()} Vendora · Multi-tenant procurement workspace
        </footer>
      </main>
    </div>
  );
}
