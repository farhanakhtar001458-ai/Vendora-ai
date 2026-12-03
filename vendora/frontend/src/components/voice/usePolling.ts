'use client';

import { useEffect, useRef } from 'react';

/**
 * Re-runs `callback` on an interval while the tab is visible.
 * Pass `null` to stop polling (for example once every call is terminal).
 */
export function usePolling(callback: () => void | Promise<void>, intervalMs: number | null): void {
  const saved = useRef(callback);
  useEffect(() => {
    saved.current = callback;
  }, [callback]);
  useEffect(() => {
    if (!intervalMs) return;
    const tick = () => {
      if (document.visibilityState === 'visible') void saved.current();
    };
    const id = window.setInterval(tick, intervalMs);
    return () => window.clearInterval(id);
  }, [intervalMs]);
}
