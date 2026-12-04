/** Renew before the signed preview expires, including older API responses. */
export function previewRefreshDelay(expiresAt?: string | null, now = Date.now()): number {
  const expiry = expiresAt ? Date.parse(expiresAt) : NaN;
  if (!Number.isFinite(expiry)) return 30 * 60_000;
  return Math.max(15_000, Math.min(30 * 60_000, expiry - now - 60_000));
}
