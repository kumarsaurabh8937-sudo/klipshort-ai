'use client';
import { useParams } from 'next/navigation';
import { useJobStatus } from '@/hooks/useJobStatus';
import { UploadProgress } from '@/components/upload/UploadProgress';
import { ClipPlayer, resultClips } from '@/components/dashboard/ClipPlayer';
import { RetryJobButton } from '@/components/dashboard/RetryJobButton';
import { ArrowLeft, Loader2, AlertCircle, RefreshCw, Sparkles, Upload, Clock3 } from 'lucide-react';
import Link from 'next/link';

export default function ShortsPage() {
  const params = useParams<{ jobId: string }>();
  const { status, loading, error, refresh } = useJobStatus(params?.jobId ?? null);
  const done = status?.status === 'completed';
  const expired = status?.status === 'expired';
  const failed = status?.status === 'failed';
  const stage = status?.status === 'completed' ? 'done' : status?.status === 'failed' ? 'error' : status?.status ?? 'queued';
  return <main className="min-h-screen bg-[#121212] pb-12">
    <nav className="border-b border-white/10"><div className="mx-auto flex h-16 max-w-6xl items-center justify-between px-4 sm:px-6">
      <Link href="/dashboard" className="inline-flex items-center gap-2 text-sm text-slate-400 hover:text-white"><ArrowLeft size={16} /> Dashboard</Link>
      <Link href="/" className="inline-flex items-center gap-2 text-sm font-semibold"><Sparkles size={16} className="text-purple-300" /> KlipShort AI</Link>
    </div></nav>
    <div className="mx-auto max-w-6xl px-4 pt-8 sm:px-6 sm:pt-12">
      <header className="mb-8"><p className="text-xs uppercase tracking-widest text-purple-300 mb-3">Your content, reimagined</p>
        <h1 className="text-3xl font-bold">{done ? 'Your shorts are ready.' : expired ? 'These shorts have expired.' : failed ? 'This job needs attention.' : 'Creating your next shorts.'}</h1>
        <p className="mt-3 text-sm text-slate-400 break-words">{status?.filename ?? 'Connecting to your video…'}</p>
      </header>
      {error && <div role="alert" className="mb-6 flex flex-wrap items-center gap-3 rounded-2xl border border-red-400/20 p-4 text-sm text-red-300"><AlertCircle size={18} /><p className="flex-1">{error}</p><button disabled={loading} onClick={refresh} className="flex items-center gap-2"><RefreshCw size={14} /> Reconnect</button></div>}
      {loading && !status && <div role="status" className="flex justify-center gap-3 p-20 text-slate-400"><Loader2 className="animate-spin" /> Loading your pipeline…</div>}
      {status && <>
        <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1.3fr)_minmax(0,.9fr)]">
          <UploadProgress stage={stage} uploadPercent={100} processPercent={status.progress} step={status.step ?? undefined}
            stageIndex={status.stage_index} retryCount={status.retry_count} errorMessage={status.error_message ?? undefined} />
          <aside className="rounded-3xl border border-white/10 bg-[#1E1E1E] p-6 space-y-5">
            <h2 className="text-lg font-semibold">{done ? `${resultClips(status).length} vertical short${resultClips(status).length > 1 ? 's' : ''}` : 'Your AI pipeline'}</h2>
            <p className="text-sm text-slate-400 capitalize">Captions: {status.caption_language}</p>
            {status.expires_at && <p className="text-sm text-slate-400">Download before {new Date(status.expires_at).toLocaleString()}</p>}
            {!done && !failed && !expired && <p className="flex gap-2 text-sm text-slate-400"><Clock3 size={18} /> You can return from your dashboard while processing continues.</p>}
            {failed && <RetryJobButton jobId={status.job_id} onQueued={refresh} refundPending={status.refund_pending} />}
            {(failed || expired) && <Link href="/#upload-section" className="inline-flex items-center gap-2 text-sm text-purple-300"><Upload size={16} /> Upload a new source</Link>}
            {done && <p className="text-sm text-slate-400">Review captions and framing before sharing. Hook scores are AI estimates.</p>}
          </aside>
        </div>
        {done && <div className="mt-8 grid items-start gap-5 sm:grid-cols-2 lg:grid-cols-3">
          {resultClips(status).map(clip => <ClipPlayer key={clip.index} jobId={status.job_id} clip={clip} onRefresh={refresh} refreshing={loading} />)}
        </div>}
      </>}
    </div>
  </main>;
}
