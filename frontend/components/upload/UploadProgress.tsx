'use client';

import { motion, useReducedMotion } from 'framer-motion';
import { AlertCircle, Check, CheckCircle2, Clock3, Loader2, RotateCcw, Sparkles, Upload } from 'lucide-react';
import { clampProgress, PIPELINE_STEPS, pipelineStage } from '@/lib/pipeline';

type UploadStage = 'idle' | 'uploading' | 'queued' | 'processing' | 'done' | 'error' | 'expired';
interface UploadProgressProps {
  stage: UploadStage;
  uploadPercent: number;
  processPercent: number;
  step?: string;
  stageIndex?: number;
  retryCount?: number;
  errorMessage?: string;
  filename?: string;
  onCancel?: () => void;
  onRetry?: () => void;
}

export function UploadProgress({ stage, uploadPercent, processPercent, step, stageIndex,
  retryCount = 0, errorMessage, filename, onCancel, onRetry }: UploadProgressProps) {
  const reduceMotion = useReducedMotion();
  if (stage === 'idle') return null;
  const done = stage === 'done' || stage === 'expired';
  const failed = stage === 'error';
  const active = stage === 'processing';
  const progress = clampProgress(done ? 100 : stage === 'uploading' ? uploadPercent : processPercent);
  const current = done ? 9 : pipelineStage(processPercent, stageIndex);
  const completed = done ? 9 : active || failed ? Math.max(0, current - 1) : 0;
  const title = stage === 'expired' ? 'These shorts have expired' : done ? 'Your shorts are ready' : failed ? 'Processing interrupted'
    : stage === 'uploading' ? 'Uploading your video' : stage === 'queued'
      ? retryCount ? 'Preparing an automatic retry' : 'You’re in the queue' : 'Creating your next shorts';
  const feedback = stage === 'expired' ? 'Processing finished. The download retention period has ended.' : done ? 'All nine stages completed.' : failed ? 'Review the error below to continue.'
    : stage === 'uploading' ? progress === 100 ? 'Upload received. Securing the source before processing…' : 'Keep this tab open while your video uploads.'
      : stage === 'queued' ? retryCount ? `Retry ${retryCount} of 2 starts shortly. No action needed.` : 'Waiting for an available processing worker.'
        : `Stage ${Math.max(1, current)} of 9 · ${PIPELINE_STEPS[Math.max(0, current - 1)].description}`;
  const HeaderIcon = failed ? AlertCircle : done ? CheckCircle2 : stage === 'uploading' ? Upload : Sparkles;

  return (
    <section aria-label="AI video processing pipeline" className="overflow-hidden rounded-3xl border border-white/10 bg-[#1E1E1E] shadow-[0_16px_60px_rgba(0,0,0,0.25)]">
      <div className="border-b border-white/10 bg-gradient-to-br from-neon-purple/10 via-transparent to-neon-blue/5 p-5 sm:p-6">
        <div className="flex items-start justify-between gap-3">
          <div className="flex min-w-0 items-center gap-3">
            <div className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl border ${failed ? 'border-red-400/20 bg-red-400/10 text-red-400' : done ? 'border-neon-green/20 bg-neon-green/10 text-neon-green' : 'border-neon-purple/30 bg-neon-purple/10 text-neon-purple'}`}><HeaderIcon size={21} /></div>
            <div className="min-w-0"><p className="mb-1 text-[10px] font-semibold uppercase tracking-[0.2em] text-slate-400">KlipShort AI pipeline</p><h2 className="text-lg font-semibold text-white">{title}</h2>{filename && <p className="mt-1 truncate text-xs text-slate-400">{filename}</p>}</div>
          </div>
          <span className={`shrink-0 rounded-lg border px-2.5 py-1.5 text-xs font-medium ${failed ? 'border-red-400/20 text-red-300' : done ? 'border-neon-green/20 text-neon-green' : 'border-neon-purple/20 text-purple-300'}`}>{done ? '9 / 9' : `${completed} / 9`}</span>
        </div>
        <div className="mb-2 mt-6 flex items-center justify-between gap-4 text-xs"><span className="text-slate-300">{stage === 'uploading' ? 'Source upload' : 'Overall progress'}</span><span className="font-mono font-semibold text-purple-300">{progress}%</span></div>
        <div role="progressbar" aria-label={stage === 'uploading' ? 'Source upload progress' : 'AI processing progress'} aria-valuenow={progress} aria-valuemin={0} aria-valuemax={100} className="h-2 overflow-hidden rounded-full bg-black/30">
          <motion.div initial={false} animate={{ width: `${progress}%` }} transition={{ duration: reduceMotion ? 0 : 0.6 }} className={`h-full rounded-full ${failed ? 'bg-red-400' : done ? 'bg-neon-green' : 'bg-gradient-to-r from-[#A855F7] to-[#3B82F6]'}`} />
        </div>
        <p role="status" className="mt-3 text-xs leading-relaxed text-slate-400">{active && step ? step : feedback}</p>
        {active && <p className="mt-1 text-[11px] text-slate-500">Estimated timing varies with video length and your device. The first transcription may take longer while the model loads.</p>}
      </div>
      <ol className="space-y-1 p-3 sm:p-4">
        {PIPELINE_STEPS.map((item, index) => {
          const number = index + 1;
          const isComplete = number <= completed;
          const isCurrent = (active || failed) && number === current;
          return (
            <li key={item.title} aria-current={isCurrent ? 'step' : undefined} className={`flex items-start gap-3 rounded-xl border p-3 transition-colors ${isCurrent ? failed ? 'border-red-400/20 bg-red-400/5' : 'border-neon-purple/25 bg-neon-purple/10' : 'border-transparent'}`}>
              <span className={`mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full border text-[11px] font-medium ${isComplete ? 'border-[#10B981]/25 bg-[#10B981]/10 text-[#10B981]' : isCurrent ? failed ? 'border-red-400/30 text-red-400' : 'border-neon-purple/40 text-purple-300' : 'border-white/10 text-slate-500'}`}>
                {isComplete ? <Check size={14} aria-hidden="true" /> : isCurrent ? failed ? <AlertCircle size={14} /> : <Loader2 size={14} className="animate-spin motion-reduce:animate-none" /> : String(number).padStart(2, '0')}
              </span>
              <div className="min-w-0 flex-1"><p className={`text-sm font-medium ${isCurrent ? 'text-white' : isComplete ? 'text-slate-300' : 'text-slate-500'}`}>{item.title}</p>{isCurrent && <p className="mt-1 text-xs leading-relaxed text-slate-400">{failed ? 'This stage could not finish.' : item.description}</p>}</div>
              <span className={`mt-1 text-[10px] ${isComplete ? 'text-neon-green' : isCurrent ? failed ? 'text-red-300' : 'text-purple-300' : 'text-slate-500'}`}>{isComplete ? 'Done' : isCurrent ? failed ? 'Failed' : 'Running' : 'Pending'}</span>
            </li>
          );
        })}
      </ol>
      {(failed || stage === 'queued') && <div className={`mx-5 mb-5 rounded-xl border p-4 ${failed ? 'border-red-400/20 bg-red-400/5' : 'border-white/10 bg-black/10'}`}>
        <div className="flex items-start gap-2 text-xs leading-relaxed text-slate-300">{failed ? <AlertCircle size={16} className="shrink-0 text-red-400" /> : <Clock3 size={16} className="shrink-0 text-amber-300" />}<p>{failed ? errorMessage || 'The upload or processing could not finish. Please try again.' : step || feedback}</p></div>
        {failed && (onRetry || onCancel) && <button onClick={onRetry ?? onCancel} className="mt-3 inline-flex items-center gap-2 rounded-lg border border-purple-400/30 px-3 py-2 text-xs font-semibold text-purple-300 hover:bg-neon-purple/10"><RotateCcw size={13} /> Try another upload</button>}
      </div>}
    </section>
  );
}
export default UploadProgress;
