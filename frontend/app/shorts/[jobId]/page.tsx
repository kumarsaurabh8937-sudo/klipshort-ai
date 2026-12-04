'use client';

import { useParams, useRouter } from 'next/navigation';
import { useJobStatus } from '@/hooks/useJobStatus';
import { UploadProgress } from '@/components/upload/UploadProgress';
import { Download, ArrowLeft, Loader2, AlertCircle, RefreshCw, Film, ScanLine, Sparkles, Upload, Clock3 } from 'lucide-react';
import Link from 'next/link';
import { useState, useEffect, useRef } from 'react';
import { downloadJob } from '@/lib/api';
import toast from 'react-hot-toast';

const BADGES = {
  queued: { label: 'Queued', style: 'border-amber-400/25 bg-amber-400/10 text-amber-300' },
  processing: { label: 'AI at work', style: 'border-purple-400/25 bg-purple-400/10 text-purple-300' },
  completed: { label: 'Ready to share', style: 'border-emerald-400/25 bg-emerald-400/10 text-emerald-300' },
  failed: { label: 'Needs attention', style: 'border-red-400/25 bg-red-400/10 text-red-300' },
  expired: { label: 'Expired', style: 'border-white/10 bg-white/5 text-slate-400' },
};

export default function ShortsPage() {
  const params = useParams<{ jobId: string }>();
  const router = useRouter();
  const { status, loading, error, refresh } = useJobStatus(params?.jobId ?? null);
  const [previewError, setPreviewError] = useState(false);
  const [downloading, setDownloading] = useState(false);
  const automaticRetries = useRef(0);
  // Clear the old playback failure only after a fresh status response arrives.
  useEffect(() => { setPreviewError(false); }, [status]);
  const refreshPreview = () => { automaticRetries.current = 0; refresh(); };
  const recoverPreview = () => {
    setPreviewError(true);
    if (automaticRetries.current < 1) {
      automaticRetries.current += 1;
      refresh();
    }
  };
  const download = async () => {
    if (!status) return;
    setDownloading(true);
    try { await downloadJob(status.job_id); }
    catch (cause) { toast.error(cause instanceof Error ? cause.message : 'Unable to download. Please retry.'); }
    finally { setDownloading(false); }
  };
  const done = status?.status === 'completed';
  const expired = status?.status === 'expired';
  const failed = status?.status === 'failed';
  const badge = status ? BADGES[status.status] : null;
  const stage = status?.status === 'completed' ? 'done' : status?.status === 'failed' ? 'error' : status?.status ?? 'queued';

  return (
    <main className="min-h-screen bg-[#121212] pb-12">
      <nav className="border-b border-white/10 bg-[#121212]/90">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between gap-4 px-4 sm:px-6">
          <Link href="/dashboard" className="inline-flex items-center gap-2 text-sm text-slate-400 transition-colors hover:text-white"><ArrowLeft size={16} /> Dashboard</Link>
          <Link href="/" className="inline-flex items-center gap-2 text-sm font-semibold"><Sparkles size={16} className="text-neon-purple" /><span className="text-gradient-purple-blue">KlipShort AI</span></Link>
        </div>
      </nav>
      <div className="mx-auto max-w-6xl px-4 pt-8 sm:px-6 sm:pt-12">
        <header className="mb-8 flex flex-wrap items-end justify-between gap-4">
          <div className="min-w-0 flex-1"><p className="mb-3 text-[10px] font-semibold uppercase tracking-[0.25em] text-purple-300">Your content, reimagined</p><h1 className="text-2xl font-bold tracking-tight text-white sm:text-3xl">{done ? 'Meet your next short.' : expired ? 'This short has expired.' : 'From long video to scroll-stopper.'}</h1><p className="mt-3 truncate text-sm text-slate-400">{status?.filename ?? 'Connecting to your video…'}</p></div>
          {badge && <span className={`inline-flex items-center gap-2 rounded-full border px-3 py-1.5 text-xs font-medium ${badge.style}`}><span className="h-1.5 w-1.5 rounded-full bg-current" />{badge.label}</span>}
        </header>
        {error && <div role="alert" className="mb-6 flex flex-wrap items-center gap-3 rounded-2xl border border-red-400/20 bg-red-400/5 p-4 text-sm text-red-300"><AlertCircle size={18} /><p className="min-w-0 flex-1">{error}</p><button onClick={refresh} disabled={loading} className="inline-flex items-center gap-2 rounded-lg border border-red-400/25 px-3 py-2 disabled:opacity-50"><RefreshCw size={14} /> Reconnect</button></div>}
        {loading && !status && <div role="status" className="flex items-center justify-center gap-3 rounded-3xl border border-white/10 bg-[#1E1E1E] py-24 text-sm text-slate-400"><Loader2 size={22} className="animate-spin text-purple-300" /> Loading your pipeline…</div>}
        {status && <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1.3fr)_minmax(0,0.9fr)] lg:gap-8">
          <UploadProgress stage={stage} uploadPercent={100} processPercent={status.progress} step={status.step ?? undefined} stageIndex={status.stage_index} retryCount={status.retry_count} errorMessage={status.error_message ?? undefined} onRetry={() => router.push('/#upload-section')} />
          <aside className="space-y-4 lg:sticky lg:top-6">
            <div className="overflow-hidden rounded-3xl border border-white/10 bg-[#1E1E1E] p-5 sm:p-6">
              <div className="mb-5 flex items-center justify-between gap-3"><h2 className="inline-flex items-center gap-2 text-sm font-semibold text-slate-200"><Film size={16} className="text-purple-300" /> Your vertical short</h2><span className="rounded-md border border-white/10 px-2 py-1 text-[10px] font-medium text-slate-400">9:16</span></div>
              <div className="relative mx-auto aspect-[9/16] w-full max-w-[280px] overflow-hidden rounded-2xl border border-white/10 bg-[#121212]">
                {done && status.output_url && !previewError ? <video key={status.output_url} src={status.output_url} controls playsInline preload="metadata" aria-label="Your completed KlipShort video" onError={recoverPreview} onLoadedData={() => { automaticRetries.current = 0; }} className="h-full w-full object-contain" /> : <div className="absolute inset-0 flex flex-col items-center justify-center bg-[radial-gradient(ellipse_at_center,rgba(168,85,247,0.12),transparent_70%)] px-6 text-center">
                  <div className="absolute inset-x-5 top-5 flex justify-between"><span className="h-5 w-5 rounded-tl-lg border-l border-t border-purple-400/25" /><span className="h-5 w-5 rounded-tr-lg border-r border-t border-purple-400/25" /></div>
                  <div className="mb-5 flex h-16 w-16 items-center justify-center rounded-2xl border border-purple-400/20 bg-purple-400/5"><ScanLine size={28} className="text-purple-300" /></div>
                  <p className="text-sm font-semibold text-slate-200">{expired ? 'Preview expired' : failed ? 'Let’s try that again' : done ? 'Preview unavailable' : 'Your best moment is on its way'}</p><p className="mt-2 text-xs leading-relaxed text-slate-500">{expired ? 'Videos are kept for seven days. Upload the source again to create a new short.' : failed ? 'Check the processing error and try another upload.' : done ? 'Refresh the preview to request a new download link.' : 'Your finished video will appear here when all stages are complete.'}</p>
                  <div className="absolute inset-x-5 bottom-5 flex justify-between"><span className="h-5 w-5 rounded-bl-lg border-b border-l border-purple-400/25" /><span className="h-5 w-5 rounded-br-lg border-b border-r border-purple-400/25" /></div>
                </div>}
              </div>
              {done && <button onClick={() => void download()} disabled={downloading} className="mt-5 flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-[#A855F7] to-[#3B82F6] px-4 py-3.5 text-sm font-semibold text-white transition-opacity hover:opacity-90 disabled:opacity-50">{downloading ? <Loader2 size={17} className="animate-spin" /> : <Download size={17} />}{downloading ? 'Downloading…' : 'Download short'}</button>}
              {done && <button onClick={refreshPreview} disabled={loading} className="mt-3 flex w-full items-center justify-center gap-2 py-2 text-xs text-slate-400 hover:text-purple-300 disabled:opacity-50"><RefreshCw size={13} className={loading ? 'animate-spin' : ''} /> Refresh preview / download link</button>}
              {(failed || expired) && <Link href="/#upload-section" className="mt-5 flex items-center justify-center gap-2 rounded-xl bg-neon-gradient px-4 py-3 text-sm font-semibold text-white"><Upload size={16} /> Create a new short</Link>}
              {!done && !expired && !failed && <p className="mt-4 flex items-center justify-center gap-2 text-[11px] text-slate-500"><Clock3 size={12} /> You can return to this page from your dashboard.</p>}
            </div>
            <div className="flex flex-wrap gap-x-5 gap-y-2 rounded-2xl border border-white/10 bg-[#1E1E1E]/50 px-5 py-4 text-xs text-slate-400"><span className="capitalize">Captions: <span className="text-slate-200">{status.caption_language}</span></span>{status.duration != null && <span>Duration: <span className="text-slate-200">{status.duration}s</span></span>}{status.expires_at && <span>Available until <span className="text-slate-200">{new Date(status.expires_at).toLocaleDateString()}</span></span>}</div>
          </aside>
        </div>}
      </div>
    </main>
  );
}
