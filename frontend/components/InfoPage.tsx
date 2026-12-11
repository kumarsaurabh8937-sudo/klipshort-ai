import Link from 'next/link';
import type { ReactNode } from 'react';

export function InfoPage({ title, children }: { title: string; children: ReactNode }) {
  return <main className="mx-auto max-w-3xl px-6 py-16">
    <Link href="/" className="text-purple-300">← KlipShort AI</Link>
    <h1 className="mt-8 mb-8 text-3xl font-bold">{title}</h1>
    <article className="space-y-6 text-text-muted leading-relaxed [&_h2]:text-white [&_h2]:font-semibold [&_h2]:text-xl [&_p]:mt-2">{children}</article>
    <nav className="mt-12 flex flex-wrap gap-6 border-t border-[#333] pt-6 text-sm text-purple-300" aria-label="Information">
      <Link href="/about">About</Link><Link href="/pricing">Pricing</Link>
      <Link href="/terms">Terms</Link><Link href="/privacy">Privacy</Link><Link href="/refunds">Refunds</Link><Link href="/support">Support</Link>
    </nav>
  </main>;
}
