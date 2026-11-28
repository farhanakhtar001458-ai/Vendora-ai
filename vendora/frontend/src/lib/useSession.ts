'use client';

import { useCallback, useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { api, cachedOrg, cachedUser, clearSession, getAccessToken, storeSession } from '@/lib/api';
import type { Organization, User } from '@/types/api';

export interface SessionState {
  user: User | null;
  org: Organization | null;
  loading: boolean;
  ready: boolean;
  signOut: () => Promise<void>;
  refresh: () => Promise<void>;
}

/**
 * Client-side session hook.
 * - Hydrates instantly from cached user/org, then verifies against `/auth/me`.
 * - A 401 clears the session and redirects to `/login`.
 * - Listens for `vendora:session` so login/logout in another tab stays in sync.
 */
export function useSession(options?: { requireAuth?: boolean }): SessionState {
  const requireAuth = options?.requireAuth ?? true;
  const router = useRouter();
  const [user, setUser] = useState<User | null>(cachedUser());
  const [org, setOrg] = useState<Organization | null>(cachedOrg());
  const [loading, setLoading] = useState(true);
  const [ready, setReady] = useState(false);

  const refresh = useCallback(async () => {
    if (!getAccessToken()) {
      setUser(null);
      setOrg(null);
      setLoading(false);
      setReady(true);
      if (requireAuth) router.replace('/login');
      return;
    }
    try {
      const me = await api.me();
      setUser(me.user);
      setOrg(me.organization);
      window.localStorage.setItem('vendora.user', JSON.stringify(me.user));
      window.localStorage.setItem('vendora.org', JSON.stringify(me.organization));
    } catch (error) {
      const status = (error as { status?: number }).status;
      if (status === 401 || status === 403) {
        clearSession();
        setUser(null);
        setOrg(null);
        if (requireAuth) router.replace('/login');
      }
    } finally {
      setLoading(false);
      setReady(true);
    }
  }, [requireAuth, router]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  useEffect(() => {
    const handler = () => {
      const nextUser = cachedUser();
      const nextOrg = cachedOrg();
      setUser(nextUser);
      setOrg(nextOrg);
      if (!nextUser && requireAuth) router.replace('/login');
    };
    window.addEventListener('vendora:session', handler);
    return () => window.removeEventListener('vendora:session', handler);
  }, [requireAuth, router]);

  const signOut = useCallback(async () => {
    try {
      await api.logout();
    } catch {
      /* logout is best-effort; local state is cleared regardless */
    }
    clearSession();
    setUser(null);
    setOrg(null);
    router.replace('/login');
  }, [router]);

  return { user, org, loading, ready, signOut, refresh };
}

export function persistSession(session: Parameters<typeof storeSession>[0]): void {
  storeSession(session);
}

export type { User, Organization };
