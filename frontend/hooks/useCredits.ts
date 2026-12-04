'use client';

import { useState, useEffect, useCallback } from 'react';
import { doc, onSnapshot } from 'firebase/firestore';
import { db } from '@/lib/firebase';
import { getCredits } from '@/lib/api';
import { useAuth } from './useAuth';

export interface CreditState {
  credits: number;
  isPaid: boolean;
  unlimited: boolean;
  plan: string;
  loading: boolean;
  refreshCredits: () => void;
}

const EMPTY = { credits: 0, isPaid: false, unlimited: false, plan: 'free', loading: false };

export function useCredits(): CreditState {
  const { user } = useAuth();
  const [state, setState] = useState({ ...EMPTY, loading: true });
  const [version, setVersion] = useState(0);
  const refreshCredits = useCallback(() => setVersion((value) => value + 1), []);

  useEffect(() => {
    if (!user?.uid || !db) {
      setState(EMPTY);
      return;
    }

    let disposed = false;
    let inFlight = false;
    let pendingRefresh = false;
    setState({ ...EMPTY, loading: true });
    const refresh = async () => {
      if (inFlight) { pendingRefresh = true; return; }
      inFlight = true;
      try {
        // Resolve entitlements on the server; promo documents are server-only.
        const balance = await getCredits();
        if (!disposed) setState({
          credits: balance.credits, isPaid: balance.is_paid, unlimited: balance.unlimited,
          plan: balance.plan, loading: false,
        });
      } catch {
        if (!disposed) setState((current) => ({ ...current, loading: false }));
      } finally {
        inFlight = false;
        if (pendingRefresh && !disposed) { pendingRefresh = false; void refresh(); }
      }
    };
    const unsub = onSnapshot(doc(db, 'users', user.uid), () => { void refresh(); }, () => { void refresh(); });
    // Code revocation changes the code, so also recheck while this page is open.
    const interval = window.setInterval(() => { void refresh(); }, 15_000);
    window.addEventListener('focus', refresh);
    return () => {
      disposed = true;
      unsub();
      window.clearInterval(interval);
      window.removeEventListener('focus', refresh);
    };
  }, [user?.uid, version]);

  return { ...state, refreshCredits };
}
