'use client';

import { useState, useEffect, useCallback } from 'react';
import { getJobStatus, type JobStatus } from '@/lib/api';
import { previewRefreshDelay } from '@/lib/media';

export function useJobStatus(jobId: string | null) {
  const [status, setStatus] = useState<JobStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [version, setVersion] = useState(0);
  const refresh = useCallback(() => setVersion((value) => value + 1), []);

  useEffect(() => { setStatus(null); }, [jobId]);
  useEffect(() => {
    if (!jobId) return;
    let disposed = false;
    let inFlight = false;
    let timer: ReturnType<typeof setTimeout>;
    setLoading(true);
    const poll = async () => {
      if (disposed || inFlight) return;
      inFlight = true;
      clearTimeout(timer);
      try {
        const data = await getJobStatus(jobId);
        if (disposed) return;
        setStatus(data);
        setError(null);
        if (data.status === 'completed') {
          timer = setTimeout(poll, data.output_url ? previewRefreshDelay(data.output_url_expires_at) : 10000);
        } else if (data.refund_pending || !['failed', 'expired'].includes(data.status)) timer = setTimeout(poll, 3000);
      } catch (cause) {
        if (!disposed) {
          setError(cause instanceof Error ? cause.message : 'Unable to fetch the latest status.');
          timer = setTimeout(poll, 10000);
        }
      } finally { inFlight = false; if (!disposed) setLoading(false); }
    };
    const onVisible = () => { if (document.visibilityState === 'visible') void poll(); };
    const onFocus = () => { void poll(); };
    document.addEventListener('visibilitychange', onVisible);
    window.addEventListener('focus', onFocus);
    void poll();
    return () => {
      disposed = true; clearTimeout(timer);
      document.removeEventListener('visibilitychange', onVisible);
      window.removeEventListener('focus', onFocus);
    };
  }, [jobId, version]);

  return { status, error, loading, refresh };
}
