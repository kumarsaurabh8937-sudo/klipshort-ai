'use client';
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { InfoPage } from '@/components/InfoPage';
import { getBillingCatalog, type BillingCatalog } from '@/lib/billing';
export default function PricingPage() {
  const [catalog, setCatalog] = useState<BillingCatalog | null>(null);
  const [error, setError] = useState(false);
  useEffect(() => {
    let disposed = false;
    getBillingCatalog().then(value => { if (!disposed) setCatalog(value); }).catch(() => { if (!disposed) setError(true); });
    return () => { disposed = true; };
  }, []);
  return <InfoPage title="Upload credits">
    <p>One credit covers one accepted upload and up to 3 clips, depending on usable source length. Eligible new accounts receive 3 trial credits. Credit packs are one-time purchases with watermark-free output; they do not renew automatically.</p>
    {catalog?.packs.length ? <div className="grid gap-4 sm:grid-cols-3">{catalog.packs.map(pack => <section key={pack.id} className="rounded-2xl border border-purple-400/20 bg-[#1E1E1E] p-5">
      <h2>{pack.name}</h2><p className="text-2xl font-bold text-white">{new Intl.NumberFormat('en-IN', {style:'currency',currency:'INR'}).format(pack.amount/100)}</p><p>{pack.credits} upload credits</p>
    </section>)}</div> : <p>{!catalog && !error ? 'Loading credit packs…' : 'Paid credit-pack pricing will be published here before checkout opens. Trial credits remain available.'}</p>}
    {catalog?.enabled && catalog.mode === 'test' && <p className="text-amber-300">Test checkout only. Real purchases are not active.</p>}
    <p>The displayed pack amount is the order total in INR. Generated files must be downloaded within 7 days. See the refund policy for payment issues and processing-credit refunds.</p>
    <p><Link href="/dashboard" className="text-purple-300 underline">Sign in and open your dashboard</Link> to manage credits{catalog?.enabled ? ' and start checkout' : '. Paid checkout is not available yet'}.</p>
  </InfoPage>;
}
