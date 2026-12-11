'use client';

import { useEffect, useRef, useState, type FormEvent } from 'react';
import Link from 'next/link';
import { motion, AnimatePresence } from 'framer-motion';
import { X, Sparkles } from 'lucide-react';
import { RecaptchaVerifier, signInWithPhoneNumber, type ConfirmationResult } from 'firebase/auth';
import { requireAuth } from '@/lib/firebase';
import { useAuth } from '@/hooks/useAuth';
import toast from 'react-hot-toast';

type Mode = 'signin' | 'signup' | 'reset' | 'phone';
const inputClass = 'w-full rounded-xl border border-[#444] bg-[#121212] px-4 py-3 text-white focus:border-purple-400 focus:outline-none';
const buttonClass = 'w-full rounded-xl px-4 py-3 font-medium disabled:opacity-50 bg-neon-gradient text-white';

function authMessage(error: unknown): string {
  const code = (error as { code?: string })?.code;
  const messages: Record<string, string> = {
    'auth/invalid-credential': 'Email or password is incorrect.',
    'auth/email-already-in-use': 'This email already has an account. Sign in or reset your password.',
    'auth/weak-password': 'Use a stronger password with at least 6 characters.',
    'auth/invalid-phone-number': 'Enter a phone number with country code, for example +919876543210.',
    'auth/invalid-verification-code': 'That code is incorrect. Check the SMS and try again.',
    'auth/code-expired': 'This code expired. Request a new code.',
    'auth/too-many-requests': 'Too many attempts. Please wait before trying again.',
    'auth/operation-not-allowed': 'This sign-in method is not enabled yet. Please use Google or contact support.',
    'auth/unauthorized-domain': 'Sign-in is not enabled for this domain. Please contact support.',
    'auth/captcha-check-failed': 'Verification failed. Please try sending the code again.',
    'auth/popup-closed-by-user': 'The sign-in window was closed.',
    'auth/network-request-failed': 'Connection failed. Check your internet and try again.',
  };
  return messages[code ?? ''] ?? 'Sign-in could not be completed. Please try again.';
}

export function AuthModal({ isOpen, onClose }: { isOpen: boolean; onClose: () => void }) {
  const { signInWithGoogle, signInWithEmail, signUpWithEmail, resetPassword, refreshUser } = useAuth();
  const [mode, setMode] = useState<Mode>('signin');
  const [loading, setLoading] = useState(false);
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [phone, setPhone] = useState('+91');
  const [otp, setOtp] = useState('');
  const [confirmation, setConfirmation] = useState<ConfirmationResult | null>(null);
  const [resendAt, setResendAt] = useState(0);
  const [clock, setClock] = useState(0);
  const [error, setError] = useState('');
  const verifier = useRef<RecaptchaVerifier | null>(null);
  const captchaElement = useRef<HTMLDivElement>(null);
  // Ignore completions from a modal that has been closed or replaced.
  const generation = useRef(0);

  useEffect(() => {
    generation.current++;
    if (!isOpen) {
      verifier.current?.clear();
      verifier.current = null;
      setConfirmation(null); setOtp(''); setPassword(''); setError(''); setLoading(false);
    }
    return () => { verifier.current?.clear(); verifier.current = null; };
  }, [isOpen]);

  useEffect(() => {
    if (!confirmation || !isOpen) return;
    const timer = setInterval(() => setClock(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [confirmation, isOpen]);

  const changeMode = (next: Mode) => {
    generation.current++;
    verifier.current?.clear(); verifier.current = null;
    setMode(next); setError(''); setPassword(''); setOtp(''); setConfirmation(null);
  };

  const execute = async (action: () => Promise<unknown>, success?: string, close = true) => {
    const requestGeneration = generation.current;
    setLoading(true); setError('');
    try {
      await action();
      if (requestGeneration !== generation.current) return;
      if (success) toast.success(success);
      if (close) onClose();
    } catch (err) {
      if (requestGeneration === generation.current) setError(authMessage(err));
    } finally {
      if (requestGeneration === generation.current) setLoading(false);
    }
  };

  const sendCode = async () => {
    if (!/^\+[1-9]\d{7,14}$/.test(phone.trim())) {
      setError('Enter your full phone number with country code, for example +919876543210.');
      return;
    }
    if (Date.now() < resendAt) return;
    await execute(async () => {
      verifier.current?.clear(); verifier.current = null;
      if (!captchaElement.current) throw new Error('Verification unavailable');
      const active = new RecaptchaVerifier(requireAuth(), captchaElement.current, { size: 'invisible' });
      verifier.current = active;
      const result = await signInWithPhoneNumber(requireAuth(), phone.trim(), active);
      setConfirmation(result); setResendAt(Date.now() + 60000); setClock(Date.now());
    }, 'Verification code sent.', false);
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (mode === 'phone') {
      if (!confirmation) { void sendCode(); return; }
      void execute(async () => { await confirmation.confirm(otp); await refreshUser(); }, 'Signed in.');
    } else if (mode === 'reset') {
      void execute(() => resetPassword(email.trim()), 'If this email has an account, a reset link is on its way.', false);
    } else {
      void execute(() => mode === 'signup' ? signUpWithEmail(email.trim(), password) : signInWithEmail(email.trim(), password), 'Signed in.');
    }
  };
  const resendSeconds = Math.max(0, Math.ceil((resendAt - clock) / 1000));

  return <AnimatePresence>{isOpen && <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
    className="fixed inset-0 z-50 flex items-center justify-center overflow-y-auto p-4 bg-black/80 backdrop-blur"
    onClick={(e) => { if (e.target === e.currentTarget && !loading) onClose(); }}>
    <motion.div role="dialog" aria-modal="true" aria-labelledby="auth-title" initial={{ scale: .95, y: 20 }} animate={{ scale: 1, y: 0 }}
      className="w-full max-w-md rounded-3xl border border-purple-500/30 bg-[#1E1E1E] p-6 shadow-2xl">
      <div className="flex items-center justify-between mb-5"><div className="flex items-center gap-3">
        <Sparkles className="text-purple-400" /><h2 id="auth-title" className="font-bold text-lg">Welcome to KlipShort AI</h2>
      </div><button type="button" aria-label="Close sign in" disabled={loading} onClick={onClose}><X size={20} /></button></div>
      <p className="text-text-muted text-sm mb-5">New accounts receive 3 trial credits.</p>
      <button disabled={loading} onClick={() => void execute(signInWithGoogle, 'Signed in.')}
        className="w-full rounded-xl border border-[#444] bg-[#292929] px-4 py-3 mb-4 disabled:opacity-50">Continue with Google</button>
      <div className="flex gap-2 mb-5">{(['signin', 'phone'] as const).map((item) =>
        <button key={item} disabled={loading} onClick={() => changeMode(item)}
          className={`flex-1 rounded-lg p-2 text-sm ${(item === 'phone' ? mode === 'phone' : mode !== 'phone') ? 'bg-purple-500/20 text-purple-200' : 'text-text-muted'}`}>
          {item === 'phone' ? 'Mobile OTP' : 'Email'}</button>)}</div>
      <form onSubmit={submit} className="space-y-4">
        <h3 className="font-medium">{mode === 'signup' ? 'Create your account' : mode === 'reset' ? 'Reset password' : mode === 'phone' ? 'Sign in with your phone' : 'Sign in with email'}</h3>
        {mode === 'phone' ? <>
          <label className="block text-sm">Phone number<input aria-label="Phone number" className={inputClass + ' mt-2'} type="tel" autoComplete="tel"
            required value={phone} disabled={!!confirmation || loading} onChange={e => setPhone(e.target.value)} /></label>
          <p className="text-xs text-text-muted">Google processes your phone number for abuse prevention. SMS rates may apply.</p>
          {confirmation && <><label className="block text-sm">SMS code<input aria-label="SMS code" className={inputClass + ' mt-2'}
            autoComplete="one-time-code" inputMode="numeric" pattern="[0-9]{6}" maxLength={6} required value={otp} onChange={e => setOtp(e.target.value.replace(/\D/g, ''))} /></label>
            <div className="flex justify-between text-sm"><button type="button" disabled={loading} onClick={() => { setConfirmation(null); setOtp(''); }}>Change number</button>
              <button type="button" disabled={loading || resendSeconds > 0} onClick={() => void sendCode()} className="disabled:opacity-40">
                {resendSeconds > 0 ? `Resend in ${resendSeconds}s` : 'Resend code'}</button></div></>}
        </> : <>
          <label className="block text-sm">Email<input aria-label="Email" type="email" autoComplete="email" className={inputClass + ' mt-2'} required value={email} onChange={e => setEmail(e.target.value)} /></label>
          {mode !== 'reset' && <label className="block text-sm">Password<input aria-label="Password" type="password" minLength={6} autoComplete={mode === 'signup' ? 'new-password' : 'current-password'}
            className={inputClass + ' mt-2'} required value={password} onChange={e => setPassword(e.target.value)} /></label>}
        </>}
        {error && <p role="alert" className="text-sm text-red-300">{error}</p>}
        <button type="submit" disabled={loading} className={buttonClass}>{loading ? 'Please wait…' : mode === 'phone' ? confirmation ? 'Verify & sign in' : 'Send verification code' : mode === 'signup' ? 'Create account' : mode === 'reset' ? 'Send reset link' : 'Sign in'}</button>
        {mode !== 'phone' && <div className="flex justify-between gap-3 text-sm text-purple-300">
          <button type="button" disabled={loading} onClick={() => changeMode(mode === 'signup' || mode === 'reset' ? 'signin' : 'signup')}>{mode === 'signin' ? 'Create account' : 'Back to sign in'}</button>
          {mode !== 'reset' && <button type="button" disabled={loading} onClick={() => changeMode('reset')}>Forgot password?</button>}
        </div>}
      </form>
      <div ref={captchaElement} />
      <p className="mt-6 text-center text-xs text-text-muted">By signing in, you agree to our <Link href="/terms" className="underline">Terms</Link> and <Link href="/privacy" className="underline">Privacy Policy</Link>. <Link href="/support" className="underline">Get help</Link></p>
    </motion.div>
  </motion.div>}</AnimatePresence>;
}
export default AuthModal;
