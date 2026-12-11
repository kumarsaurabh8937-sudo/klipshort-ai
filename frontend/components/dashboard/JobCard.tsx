'use client';
import { motion } from 'framer-motion';
import { Play, Loader2, CheckCircle, AlertCircle, Clock, Timer } from 'lucide-react';
import Link from 'next/link';
import { useJobStatus } from '@/hooks/useJobStatus';
import { ClipPlayer, resultClips } from './ClipPlayer';
import { RetryJobButton } from './RetryJobButton';

export interface Job {
  id: string;
  filename: string;
  status: 'queued' | 'processing' | 'completed' | 'failed' | 'expired';
  progress: number;
  step?: string;
  stageIndex?: number;
  retryCount?: number;
  createdAt: string;
  expiresAt?: string;
  captionLang: string;
  duration?: number;
  clipCount?: number;
  refundPending?: boolean;
}

const STATUS = {
  queued: { label: 'Queued', Icon: Clock, color: 'text-amber-300' },
  processing: { label: 'Processing', Icon: Loader2, color: 'text-purple-300' },
  completed: { label: 'Completed', Icon: CheckCircle, color: 'text-emerald-300' },
  failed: { label: 'Failed', Icon: AlertCircle, color: 'text-red-300' },
  expired: { label: 'Expired', Icon: Timer, color: 'text-slate-400' },
};

export function JobCard({ job, index = 0 }: { job: Job; index?: number }) {
  const expired = !!job.expiresAt && new Date(job.expiresAt).getTime() <= Date.now();
  const state = expired ? 'expired' : job.status;
  const { status, loading, refresh, error } = useJobStatus(state === 'completed' ? job.id : null);
  const cfg = STATUS[state];
  const Icon = cfg.Icon;
  return <motion.article initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: Math.min(index * .05, .4) }}
    className="rounded-2xl bg-surface border border-[#333] p-4">
    <div className="flex flex-wrap items-center justify-between gap-4">
      <Link href={`/shorts/${job.id}`} className="flex items-center gap-3 min-w-0 flex-1">
        <span className="rounded-xl bg-purple-500/10 p-3 text-purple-300"><Play size={18} /></span>
        <div className="min-w-0"><h3 className="truncate font-semibold">{job.filename}</h3>
          <p className="mt-1 text-xs text-slate-400 capitalize">{job.captionLang} · {new Date(job.createdAt).toLocaleDateString()}{job.clipCount ? ` · ${job.clipCount} shorts` : ''}</p></div>
      </Link>
      <span className={`inline-flex items-center gap-2 text-xs ${cfg.color}`}><Icon size={14} className={state === 'processing' ? 'animate-spin' : ''} />{cfg.label}{state === 'processing' ? ` ${job.progress}%` : ''}</span>
    </div>
    {(state === 'processing' || state === 'queued') && <p className="mt-3 text-xs text-slate-400">{job.step ?? 'Queued for processing…'}</p>}
    {state === 'failed' && <div className="mt-4"><RetryJobButton jobId={job.id} refundPending={job.refundPending} /></div>}
    {state === 'completed' && <>
      {error && <p role="alert" className="mt-3 text-sm text-red-300">{error} <button onClick={refresh} className="underline">Reconnect</button></p>}
      {!status && loading && <p className="mt-4 text-sm text-slate-400">Loading your shorts…</p>}
      {status?.status === 'completed' && <div className="mt-4 grid items-start gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {resultClips(status).map(clip => <ClipPlayer key={clip.index} jobId={job.id} clip={clip} onRefresh={refresh} refreshing={loading} />)}
      </div>}
    </>}
  </motion.article>;
}
export default JobCard;
