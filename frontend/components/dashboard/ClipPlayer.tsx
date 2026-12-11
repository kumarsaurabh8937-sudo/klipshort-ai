'use client';
import { useEffect, useRef, useState } from 'react';
import { Download, Loader2, RefreshCw } from 'lucide-react';
import toast from 'react-hot-toast';
import { downloadJob, type ClipResult, type JobStatus } from '@/lib/api';

export function resultClips(job: JobStatus): ClipResult[] {
  return job.clips?.length ? job.clips : [{ index: 1, title: 'Your vertical short',
    hook_score: 0, duration: job.duration ?? 0, download_url: job.output_url, captions_preview: '' }];
}

export function ClipPlayer({ jobId, clip, onRefresh, refreshing = false }: {
  jobId: string; clip: ClipResult; onRefresh: () => void; refreshing?: boolean;
}) {
  const [error, setError] = useState(false);
  const [downloading, setDownloading] = useState(false);
  const autoRefreshes = useRef(0);
  useEffect(() => { setError(false); }, [clip.download_url]);
  const recover = () => {
    setError(true);
    if (autoRefreshes.current++ === 0) onRefresh();
  };
  const download = async () => {
    setDownloading(true);
    try { await downloadJob(jobId, clip.index); }
    catch (cause) { toast.error(cause instanceof Error ? cause.message : 'Download failed. Please retry.'); }
    finally { setDownloading(false); }
  };
  return <section className="min-w-0 rounded-2xl border border-white/10 bg-[#191919] p-4">
    <div className="flex items-center justify-between gap-3 text-xs mb-3"><h3 className="font-semibold text-purple-200">Short #{clip.index}</h3><span className="text-slate-400">{clip.duration.toFixed(1)}s · 9:16</span></div>
    <p className="mb-3 text-sm font-medium line-clamp-2" title={clip.title}>{clip.title}</p>
    <div className="mx-auto aspect-[9/16] w-full max-w-[280px] rounded-xl bg-black overflow-hidden">
      {clip.download_url && !error ? <video key={clip.download_url} src={clip.download_url} controls playsInline preload="metadata"
        aria-label={`Short ${clip.index} preview`} onError={recover} className="h-full w-full object-contain" /> :
        <div className="flex h-full flex-col items-center justify-center gap-3 px-4 text-center text-sm text-slate-400"><p>Preview unavailable. Refresh the link or download your short.</p>
          <button disabled={refreshing} onClick={() => { autoRefreshes.current = 0; onRefresh(); }} className="text-purple-300 disabled:opacity-40">Refresh preview</button></div>}
    </div>
    {clip.hook_score > 0 && <p className="mt-3 text-xs text-emerald-300">Hook score: {clip.hook_score.toFixed(0)}/100 <span className="text-slate-500">· AI estimate</span></p>}
    {clip.captions_preview && <p className="mt-2 text-xs text-slate-400 line-clamp-3">{clip.captions_preview}</p>}
    <button onClick={() => void download()} disabled={downloading} className="mt-4 w-full inline-flex justify-center items-center gap-2 rounded-xl bg-neon-gradient px-4 py-3 text-sm font-semibold disabled:opacity-50">
      {downloading ? <Loader2 size={16} className="animate-spin" /> : <Download size={16} />} {downloading ? 'Downloading…' : `Download short #${clip.index}`}</button>
    <button disabled={refreshing} onClick={() => { autoRefreshes.current = 0; onRefresh(); }} className="mt-2 flex w-full items-center justify-center gap-2 p-2 text-xs text-slate-400 disabled:opacity-50"><RefreshCw size={12} /> Refresh preview link</button>
  </section>;
}
