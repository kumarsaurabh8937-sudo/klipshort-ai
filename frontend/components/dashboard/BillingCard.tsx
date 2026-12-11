'use client';
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { CreditCard, Loader2 } from 'lucide-react';
import toast from 'react-hot-toast';
import { getBillingCatalog, createPaymentOrder, verifyPayment, checkPayment, loadCheckout,
  type BillingCatalog, type CreditPack, type PaymentResult } from '@/lib/billing';

export function BillingCard({ uid, email, name, onPurchased }: { uid: string; email: string | null; name: string | null; onPurchased: () => void }) {
  const [catalog, setCatalog] = useState<BillingCatalog | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [pending, setPending] = useState('');
  const [version, setVersion] = useState(0);
  const storageKey = `klipshort-pending-payment-${uid}`;
  useEffect(() => {
    let disposed = false;
    getBillingCatalog().then(value => { if (!disposed) { setCatalog(value); setError(''); } })
      .catch(() => { if (!disposed) setError('Unable to load credit packs. Please reconnect.'); });
    try { setPending(localStorage.getItem(storageKey) ?? ''); } catch { /* Storage can be disabled. */ }
    return () => { disposed = true; };
  }, [storageKey, version]);

  const remember = (orderId: string) => {
    setPending(orderId);
    try { if (orderId) localStorage.setItem(storageKey, orderId); else localStorage.removeItem(storageKey); } catch { /* Keep the in-memory recovery control. */ }
  };
  const finish = (result: PaymentResult) => {
    if (result.status === 'pending') { toast('Payment is pending. Check again shortly.'); return; }
    remember(''); onPurchased();
    if (result.status === 'refunded') toast('Payment was refunded; no purchase credits remain.');
    else toast.success(`Payment verified. Balance: ${result.credits_remaining ?? 0} credits.`);
  };
  const reportError = (cause: unknown) => {
    const message = cause instanceof Error ? cause.message : 'Payment could not be verified.';
    setError(message); toast.error(message);
  };
  const recover = async () => {
    if (!pending) return;
    setBusy(true); setError('');
    try { finish(await checkPayment(pending)); } catch (cause) { reportError(cause); }
    finally { setBusy(false); }
  };
  const buy = async (pack: CreditPack) => {
    setBusy(true); setError('');
    try {
      await loadCheckout();
      const order = await createPaymentOrder(pack.id);
      remember(order.order_id);
      if (!window.Razorpay) throw new Error('Checkout unavailable.');
      const checkout = new window.Razorpay({ key: order.key_id, amount: order.amount, currency: order.currency,
        name: 'KlipShort AI', description: `${order.credits} upload credits`, order_id: order.order_id,
        prefill: { email: email ?? undefined, name: name ?? undefined }, theme: { color: '#A855F7' },
        handler: (response) => { void (async () => {
          setBusy(true);
          try { finish(await verifyPayment(response)); }
          catch (cause) { reportError(cause); }
          finally { setBusy(false); }
        })(); },
        modal: { ondismiss: () => setBusy(false) },
      });
      checkout.on('payment.failed', () => { setBusy(false); setError('Payment was not completed. Check its status before starting another order.'); });
      checkout.open();
    } catch (cause) { reportError(cause); setBusy(false); }
  };
  return <section className="rounded-2xl border border-purple-400/20 bg-surface p-5">
    <h2 className="flex items-center gap-2 text-lg font-semibold"><CreditCard size={20} className="text-purple-300" /> Upload credits</h2>
    <p className="mt-2 text-sm text-slate-400">One credit per upload, up to 3 shorts. Purchased credits include watermark-free output and do not renew automatically.</p>
    {catalog?.mode === 'test' && catalog.enabled && <p className="mt-3 rounded-lg bg-amber-400/10 p-3 text-sm text-amber-300">Test checkout · No real payments. Use Razorpay test payment details.</p>}
    {catalog && !catalog.enabled && <p className="mt-4 text-sm text-slate-400">Paid credits are not available yet. Trial credits and promo codes remain available.</p>}
    {!catalog && !error && <p className="mt-4 text-sm text-slate-500">Loading credit packs…</p>}
    {catalog?.enabled && <div className="mt-4 grid gap-3 sm:grid-cols-3">{catalog.packs.map(pack => <div key={pack.id} className="rounded-xl border border-white/10 p-4">
      <h3 className="font-medium">{pack.name}</h3><p className="mt-1 text-2xl font-bold">{new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 2 }).format(pack.amount / 100)}</p>
      <p className="mt-1 text-sm text-slate-400">{pack.credits} upload credits</p><button disabled={busy || !!pending} onClick={() => void buy(pack)} className="mt-3 w-full rounded-lg bg-neon-gradient p-2 text-sm font-semibold disabled:opacity-40">Buy credits</button>
    </div>)}</div>}
    {pending && <div className="mt-4 rounded-xl border border-white/10 p-4 text-sm"><p className="break-all text-slate-400">Order: {pending}</p><p className="mt-2 text-xs text-slate-400">If you paid, check the status before starting another checkout. Captured payments are credited after server verification.</p>
      <div className="mt-3 flex flex-wrap gap-4"><button disabled={busy} onClick={() => void recover()} className="inline-flex items-center gap-2 text-purple-300 disabled:opacity-40">{busy && <Loader2 size={14} className="animate-spin" />}Check payment status</button>
        <button disabled={busy} onClick={() => remember('')} className="text-xs text-slate-500">Dismiss this order</button></div></div>}
    {error && <p role="alert" className="mt-3 text-sm text-red-300">{error} {!catalog && <button className="underline" onClick={() => setVersion(v => v + 1)}>Reconnect</button>}</p>}
    <p className="mt-4 text-xs text-slate-500"><Link href="/terms" className="underline">Purchase terms</Link> · <Link href="/refunds" className="underline">Refund policy</Link> · <Link href="/support" className="underline">Payment support</Link></p>
  </section>;
}
