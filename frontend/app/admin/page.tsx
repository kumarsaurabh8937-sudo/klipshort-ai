'use client';

import { FormEvent, useCallback, useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { ArrowLeft, Copy, Gift, RefreshCw, ShieldCheck, Users } from 'lucide-react';
import toast from 'react-hot-toast';
import { useAuth } from '@/hooks/useAuth';
import { Button } from '@/components/ui/Button';
import {
  AdminUser, PromoCode, createPromoCode, listAdminUsers, listPromoCodes,
  revokePromoCode, updateUserAccess,
} from '@/lib/api';

const inputStyle = 'w-full min-w-0 rounded-xl border border-[#444] bg-base-bg px-3 py-2.5 text-sm focus:outline-none focus:border-neon-purple disabled:opacity-50';
const panelStyle = 'rounded-2xl border border-[#333] bg-surface p-5 sm:p-6';
const cellStyle = 'px-5 py-4 text-left align-middle';

function dateLabel(value: string | null) {
  return value ? new Date(value).toLocaleDateString() : '—';
}

export default function AdminPage() {
  const router = useRouter();
  const { user, loading: authLoading } = useAuth();
  const uid = user?.uid;
  const role = user?.role;
  const [codes, setCodes] = useState<PromoCode[]>([]);
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState('');
  const [busy, setBusy] = useState('');
  const [code, setCode] = useState('');
  const [grantType, setGrantType] = useState('credits');
  const [credits, setCredits] = useState('10');
  const [userSearch, setUserSearch] = useState('');
  const [codeSearch, setCodeSearch] = useState('');
  const [codeFilter, setCodeFilter] = useState('all');
  const [grants, setGrants] = useState<Record<string, string>>({});

  const load = useCallback(async () => {
    setLoading(true); setLoadError('');
    try {
      const [nextCodes, nextUsers] = await Promise.all([listPromoCodes(), listAdminUsers()]);
      setCodes(nextCodes); setUsers(nextUsers);
    } catch (cause) {
      setLoadError(cause instanceof Error ? cause.message : 'Unable to load admin data.');
    } finally { setLoading(false); }
  }, []);

  useEffect(() => {
    if (authLoading) return;
    if (!uid) { router.replace('/'); return; }
    if (role !== 'admin') { router.replace('/dashboard'); return; }
    void load();
  }, [authLoading, uid, role, router, load]);

  const visibleUsers = useMemo(() => users.filter((item) =>
    `${item.email ?? ''} ${item.display_name ?? ''} ${item.uid}`.toLowerCase().includes(userSearch.toLowerCase())
  ), [users, userSearch]);
  const visibleCodes = useMemo(() => codes.filter((item) =>
    item.code.toLowerCase().includes(codeSearch.toLowerCase()) &&
    (codeFilter === 'all' || (codeFilter === 'active' ? item.active : !item.active))
  ).sort((a, b) => (b.created_at ?? '').localeCompare(a.created_at ?? '')), [codes, codeSearch, codeFilter]);

  async function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy('create');
    try {
      const created = await createPromoCode({
        code: code.trim(), credits: grantType === 'unlimited' ? 0 : Number(credits),
        unlimited: grantType === 'unlimited', active: true,
      });
      setCodes((current) => [created, ...current]);
      setCode(''); toast.success(`Created ${created.code}`);
    } catch (cause) { toast.error(cause instanceof Error ? cause.message : 'Unable to create code.'); }
    finally { setBusy(''); }
  }

  async function revoke(item: PromoCode) {
    setBusy(`code:${item.code}`);
    try {
      const updated = await revokePromoCode(item.code);
      setCodes((current) => current.map((entry) => entry.code === updated.code ? updated : entry));
      // Revoking an unlimited code can change access for multiple users.
      setUsers(await listAdminUsers());
      toast.success(`${item.code} revoked`);
    } catch (cause) { toast.error(cause instanceof Error ? cause.message : 'Unable to revoke code.'); }
    finally { setBusy(''); }
  }

  async function changeAccess(item: AdminUser, payload: { credits?: number; unlimited?: boolean }) {
    setBusy(`user:${item.uid}`);
    try {
      const updated = await updateUserAccess(item.uid, payload);
      setUsers((current) => current.map((entry) => entry.uid === updated.uid ? updated : entry));
      toast.success(payload.credits ? `Added ${payload.credits} credits` : payload.unlimited ? 'Unlimited access granted' : 'Unlimited access revoked');
    } catch (cause) { toast.error(cause instanceof Error ? cause.message : 'Unable to update access.'); }
    finally { setBusy(''); }
  }

  if (authLoading || !user || user.role !== 'admin') {
    return <main className="min-h-screen bg-base-bg flex items-center justify-center"><p role="status" className="text-text-muted">Checking admin access…</p></main>;
  }

  return (
    <main className="min-h-screen bg-base-bg pb-16">
      <nav className="border-b border-[#333] bg-surface">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 py-4 flex items-center justify-between gap-3">
          <Link href="/dashboard" className="inline-flex items-center gap-2 text-sm text-text-muted hover:text-white"><ArrowLeft size={16} /> Dashboard</Link>
          <span className="inline-flex items-center gap-2 text-neon-purple text-sm font-semibold"><ShieldCheck size={18} /> Admin access</span>
        </div>
      </nav>
      <div className="max-w-7xl mx-auto px-4 sm:px-6 pt-8 space-y-7">
        <header className="flex flex-wrap items-center justify-between gap-4">
          <div><h1 className="text-3xl font-bold">Admin Dashboard</h1><p className="text-text-muted mt-2">Manage invite codes, credits, and user access.</p></div>
          <Button variant="outline" onClick={() => void load()} disabled={!!busy} loading={loading} icon={<RefreshCw size={15} />}>Refresh</Button>
        </header>

        {loadError && <div role="alert" className="rounded-xl border border-red-500/30 bg-red-500/10 p-4 text-red-300">{loadError} <button onClick={() => void load()} className="underline ml-2">Retry</button></div>}

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          {[
            { label: 'Registered users', value: users.length, icon: <Users size={20} /> },
            { label: 'Active promo codes', value: codes.filter((item) => item.active).length, icon: <Gift size={20} /> },
            { label: 'Users with unlimited access', value: users.filter((item) => item.unlimited).length, icon: <ShieldCheck size={20} /> },
          ].map((stat) => <div key={stat.label} className={panelStyle}><div className="text-neon-purple mb-3">{stat.icon}</div><p className="text-3xl font-bold">{loading ? '…' : stat.value}</p><p className="text-text-muted text-sm mt-1">{stat.label}</p></div>)}
        </div>

        <section className={panelStyle} aria-labelledby="create-heading">
          <h2 id="create-heading" className="text-lg font-semibold">Create a promo / invite code</h2>
          <p className="text-text-muted text-sm mt-1">Choose a custom code. Each account can redeem it once.</p>
          <form onSubmit={create} className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 mt-5 items-end">
            <label className="text-sm space-y-2"><span>Custom code</span><input className={inputStyle} value={code} onChange={(event) => setCode(event.target.value.toUpperCase())} placeholder="WELCOME10" required minLength={3} maxLength={64} pattern="[A-Za-z0-9][A-Za-z0-9_-]{2,63}" autoComplete="off" spellCheck={false} disabled={!!busy || loading} /></label>
            <label className="text-sm space-y-2"><span>Benefit</span><select className={inputStyle} value={grantType} onChange={(event) => setGrantType(event.target.value)} disabled={!!busy || loading}><option value="credits">Free credits</option><option value="unlimited">Unlimited access</option></select></label>
            <label className="text-sm space-y-2"><span>Credits to grant</span><input className={inputStyle} type="number" min="1" max="1000000" step="1" value={grantType === 'unlimited' ? '' : credits} onChange={(event) => setCredits(event.target.value)} placeholder={grantType === 'unlimited' ? 'Unlimited' : '10'} required={grantType === 'credits'} disabled={grantType === 'unlimited' || !!busy || loading} /></label>
            <Button type="submit" loading={busy === 'create'} disabled={!!busy || loading}>Create active code</Button>
          </form>
        </section>

        <section className="rounded-2xl border border-[#333] bg-surface overflow-hidden" aria-labelledby="codes-heading">
          <div className="p-5 sm:p-6 flex flex-wrap items-center justify-between gap-4">
            <div><h2 id="codes-heading" className="text-lg font-semibold">Promo &amp; invite codes</h2><p className="text-text-muted text-sm mt-1">Revoking stops future redemption and unlimited access from that code. Granted credits stay in users’ balances.</p></div>
            <div className="flex flex-wrap gap-2"><input aria-label="Search codes" className={`${inputStyle} sm:w-44`} placeholder="Search codes" value={codeSearch} onChange={(event) => setCodeSearch(event.target.value)} /><select aria-label="Filter code status" className={`${inputStyle} sm:w-36`} value={codeFilter} onChange={(event) => setCodeFilter(event.target.value)}><option value="all">All codes</option><option value="active">Active</option><option value="revoked">Revoked</option></select></div>
          </div>
          <div className="overflow-x-auto"><table className="w-full text-sm"><thead className="bg-base-bg text-text-muted"><tr>{['Code', 'Benefit', 'Status', 'Redemptions', 'Created', 'Actions'].map((label) => <th key={label} scope="col" className={cellStyle}>{label}</th>)}</tr></thead>
            <tbody className="divide-y divide-[#333]">{!loading && visibleCodes.map((item) => <tr key={item.code}>
              <td className={`${cellStyle} font-mono font-semibold`}>{item.code}</td><td className={cellStyle}>{item.unlimited ? 'Unlimited access' : `${item.credits} credits`}</td>
              <td className={cellStyle}><span className={`rounded-full px-2.5 py-1 text-xs ${item.active ? 'bg-green-500/10 text-green-400' : 'bg-red-500/10 text-red-400'}`}>{item.active ? 'Active' : 'Revoked'}</span></td>
              <td className={cellStyle}>{item.redemption_count}</td><td className={`${cellStyle} whitespace-nowrap text-text-muted`}>{dateLabel(item.created_at)}</td>
              <td className={cellStyle}><div className="flex gap-2"><Button variant="ghost" size="sm" aria-label={`Copy ${item.code}`} onClick={async () => { try { await navigator.clipboard.writeText(item.code); toast.success('Code copied'); } catch { toast.error('Unable to copy code'); } }} icon={<Copy size={14} />} />{item.active && <Button variant="outline" size="sm" className="text-red-400" disabled={!!busy} loading={busy === `code:${item.code}`} onClick={() => void revoke(item)}>Revoke</Button>}</div></td>
            </tr>)}{(loading || visibleCodes.length === 0) && <tr><td colSpan={6} className="p-8 text-center text-text-muted">{loading ? 'Loading codes…' : 'No matching codes.'}</td></tr>}</tbody></table></div>
        </section>

        <section className="rounded-2xl border border-[#333] bg-surface overflow-hidden" aria-labelledby="users-heading">
          <div className="p-5 sm:p-6 flex flex-wrap items-center justify-between gap-4"><div><h2 id="users-heading" className="text-lg font-semibold">Registered users</h2><p className="text-text-muted text-sm mt-1">Add credits or toggle unlimited access. Revoking unlimited returns a user to their remaining credits.</p></div><input aria-label="Search users" className={`${inputStyle} sm:w-64`} placeholder="Search name, email, or UID" value={userSearch} onChange={(event) => setUserSearch(event.target.value)} /></div>
          <div className="overflow-x-auto"><table className="w-full text-sm"><thead className="bg-base-bg text-text-muted"><tr>{['User', 'Role', 'Credits', 'Access', 'Joined', 'Actions'].map((label) => <th key={label} scope="col" className={cellStyle}>{label}</th>)}</tr></thead>
            <tbody className="divide-y divide-[#333]">{!loading && visibleUsers.map((item) => <tr key={item.uid}>
              <td className={cellStyle}><p className="font-medium">{item.display_name ?? item.email ?? 'Unnamed user'}</p><p className="text-text-muted text-xs mt-1">{item.email}</p><p className="font-mono text-text-muted text-xs mt-1 break-all">{item.uid}</p></td>
              <td className={cellStyle}><span className={item.role === 'admin' ? 'text-neon-purple' : 'text-text-muted'}>{item.role}</span></td><td className={cellStyle}>{item.credits}</td><td className={`${cellStyle} whitespace-nowrap`}>{item.unlimited ? '∞ Unlimited' : 'Credit balance'}</td><td className={`${cellStyle} text-text-muted whitespace-nowrap`}>{dateLabel(item.created_at)}</td>
              <td className={cellStyle}><div className="flex flex-col gap-2 min-w-[14rem]">
                <form className="flex gap-2" onSubmit={(event) => { event.preventDefault(); void changeAccess(item, { credits: Number(grants[item.uid] ?? '10') }); }}><input aria-label={`Credits to add for ${item.email ?? item.uid}`} className={`${inputStyle} max-w-24`} type="number" min="1" max="1000000" step="1" required value={grants[item.uid] ?? '10'} onChange={(event) => setGrants((current) => ({ ...current, [item.uid]: event.target.value }))} disabled={!!busy} /><Button type="submit" variant="outline" size="sm" disabled={!!busy}>Add credits</Button></form>
                {item.role === 'admin' ? <span className="text-xs text-text-muted">Admins always have unlimited access</span> : <Button variant="outline" size="sm" className={item.unlimited ? 'text-red-400' : 'text-green-400'} disabled={!!busy} loading={busy === `user:${item.uid}`} onClick={() => void changeAccess(item, { unlimited: !item.unlimited })}>{item.unlimited ? 'Revoke unlimited' : 'Grant unlimited'}</Button>}
              </div></td>
            </tr>)}{(loading || visibleUsers.length === 0) && <tr><td colSpan={6} className="p-8 text-center text-text-muted">{loading ? 'Loading users…' : 'No matching users.'}</td></tr>}</tbody></table></div>
        </section>
      </div>
    </main>
  );
}
