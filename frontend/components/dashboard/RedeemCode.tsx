'use client';

import { FormEvent, useState } from 'react';
import { Gift } from 'lucide-react';
import { redeemCode } from '@/lib/api';
import { Button } from '@/components/ui/Button';

export function RedeemCode({ onRedeemed }: { onRedeemed: () => void }) {
  const [code, setCode] = useState('');
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  async function redeem(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true); setMessage(''); setError('');
    try {
      const balance = await redeemCode(code.trim());
      setMessage(balance.unlimited ? 'Code redeemed. You have unlimited access!' : `Code redeemed. Your balance is ${balance.credits} credits.`);
      setCode('');
      onRedeemed();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to redeem code. Please try again.');
    } finally { setBusy(false); }
  }

  return (
    <section className="rounded-2xl bg-surface border border-[#333] p-6" aria-labelledby="redeem-heading">
      <h2 id="redeem-heading" className="flex items-center gap-2 text-lg font-semibold"><Gift size={20} className="text-neon-purple" /> Redeem Code</h2>
      <p id="redeem-help" className="text-sm text-text-muted mt-1">Enter an invite or promo code for free credits or unlimited access. Each code can be redeemed once per account.</p>
      <form onSubmit={redeem} className="flex flex-col sm:flex-row gap-3 mt-4">
        <label htmlFor="redeem-code" className="sr-only">Invite or promo code</label>
        <input id="redeem-code" value={code} onChange={(event) => setCode(event.target.value.toUpperCase())}
          required minLength={3} maxLength={64} pattern="[A-Za-z0-9][A-Za-z0-9_-]{2,63}" autoComplete="off" spellCheck={false}
          aria-describedby="redeem-help" placeholder="Enter your code" disabled={busy}
          className="flex-1 min-w-0 rounded-xl bg-base-bg border border-[#444] px-4 py-2.5 text-sm focus:outline-none focus:border-neon-purple" />
        <Button type="submit" loading={busy} disabled={!code.trim()}>Redeem Code</Button>
      </form>
      {message && <p role="status" className="text-green-400 text-sm mt-3">{message}</p>}
      {error && <p role="alert" className="text-red-400 text-sm mt-3">{error}</p>}
    </section>
  );
}
