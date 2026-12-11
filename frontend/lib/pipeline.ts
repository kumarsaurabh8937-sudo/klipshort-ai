export const PIPELINE_STEPS = [
  { title: 'Downloading source from R2', description: 'Preparing your original video for the AI pipeline.', progress: 5 },
  { title: 'Whisper AI transcription', description: 'Turning speech into words with precise timestamps.', progress: 15 },
  { title: 'Viral hook extraction', description: 'Selecting distinct, high-scoring spoken moments.', progress: 25 },
  { title: 'Adaptive 9:16 framing', description: 'Following faces or preserving the full chart and slide.', progress: 40 },
  { title: 'Dynamic keyword zoom', description: 'Adding emphasis to high-energy moments.', progress: 55 },
  { title: 'Animated captions', description: 'Highlighting each word as it is spoken.', progress: 68 },
  { title: 'Auto music ducking', description: 'Normalizing speech and lowering music while you speak.', progress: 78 },
  { title: 'Watermark overlay', description: 'Applying the watermark when required by your plan.', progress: 88 },
  { title: 'Final R2 upload', description: 'Saving your finished short and preparing its download.', progress: 95 },
] as const;

export function clampProgress(value: number) {
  return Number.isFinite(value) ? Math.min(100, Math.max(0, Math.round(value))) : 0;
}

export function pipelineStage(progress: number, stageIndex?: number) {
  if (stageIndex && stageIndex >= 1 && stageIndex <= 9) return Math.floor(stageIndex);
  return PIPELINE_STEPS.reduce((stage, item, index) => progress >= item.progress ? index + 1 : stage, 0);
}
