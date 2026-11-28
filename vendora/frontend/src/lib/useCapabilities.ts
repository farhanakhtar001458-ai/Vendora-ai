'use client';

import { useEffect, useState } from 'react';
import { api } from '@/lib/api';
import type { ApiMeta } from '@/types/api';

/**
 * Server-driven capability flags (`GET /api/v1/meta`).
 *
 * `dev_simulator` is the authoritative answer to "may this UI show the vendor
 * simulator?" — the API reports false whenever ENV=production, so the control
 * disappears without a rebuild. A build-time override
 * (`NEXT_PUBLIC_DEMO_MODE=false`) can hide it earlier.
 */
export function useCapabilities(): { meta: ApiMeta | null; devSimulator: boolean } {
  const [meta, setMeta] = useState<ApiMeta | null>(null);

  useEffect(() => {
    let cancelled = false;
    api
      .meta()
      .then((value) => {
        if (!cancelled) setMeta(value);
      })
      .catch(() => {
        /* the UI degrades to "no simulator" if meta is unreachable */
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const buildAllows = process.env.NEXT_PUBLIC_DEMO_MODE !== 'false';
  return { meta, devSimulator: buildAllows && (meta?.features.dev_simulator ?? false) };
}
