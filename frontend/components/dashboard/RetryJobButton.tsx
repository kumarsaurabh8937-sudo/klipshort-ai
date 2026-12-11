'use client';
import { useState } from 'react';
import { RefreshCw } from 'lucide-react';
import toast from 'react-hot-toast';
import { retryJob } from '@/lib/api';

export function RetryJobButton({ jobId, onQueued, refundPending = false }: { jobId: string; onQueued?: () => void; refundPending?: boolean }) {
  const [busy, setBusy] = useState(false);
  const retry = async () => {
    setBusy(true);
    try { await retryJob(jobId); toast.success('Job queued again.'); onQueued?.(); }
    catch (cause) { toast.error(cause instanceof Error ? cause.message : 'Retry failed.'); }
    finally { setBusy(false); }
  };
  return <div><button disabled={busy || refundPending} onClick={() => void retry()} className="inline-flex items-center justify-center gap-2 rounded-xl bg-purple-500/20 border border-purple-400/30 px-4 py-2 text-sm text-purple-200 disabled:opacity-50"><RefreshCw size={14} className={busy ? 'animate-spin' : ''} />{refundPending ? 'Finalizing credit refund…' : busy ? 'Queueing…' : 'Retry failed job'}</button>
    <p className="mt-2 text-xs text-slate-500">A refunded job uses one credit again. Unlimited accounts remain unlimited.</p></div>;
}
