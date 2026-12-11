'use client';

import { useState, useEffect, useCallback } from 'react';
import {
  User,
  onAuthStateChanged,
  signInWithPopup,
  signOut as firebaseSignOut,
  createUserWithEmailAndPassword,
  signInWithEmailAndPassword,
  sendPasswordResetEmail,
} from 'firebase/auth';
import { doc, onSnapshot, runTransaction, serverTimestamp } from 'firebase/firestore';
import { auth, requireAuth, requireDb, googleProvider } from '@/lib/firebase';

const FREE_TRIAL_CREDITS = 3;

export interface AuthUser {
  uid: string;
  email: string | null;
  displayName: string | null;
  photoURL: string | null;
  credits: number;
  isPaid: boolean;
  plan: string;
  role: string;
}

export function useAuth() {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [loading, setLoading] = useState(true);

  const hydrateUser = useCallback(async (firebaseUser: User) => {
    const userRef = doc(requireDb(), 'users', firebaseUser.uid);
    const data = await runTransaction(requireDb(), async (transaction) => {
      const userDoc = await transaction.get(userRef);
      if (userDoc.exists()) return userDoc.data();
      const profile = {
        uid: firebaseUser.uid,
        email: firebaseUser.email,
        displayName: firebaseUser.displayName,
        photoURL: firebaseUser.photoURL,
        credits: FREE_TRIAL_CREDITS,
        isPaid: false,
        plan: 'free',
        createdAt: serverTimestamp(),
        totalJobsCreated: 0,
      };
      transaction.set(userRef, profile);
      return profile;
    });
    if (!data) throw new Error('Unable to load your profile. Please try signing in again.');
    setUser({
      uid: firebaseUser.uid,
      email: firebaseUser.email,
      displayName: firebaseUser.displayName,
      photoURL: firebaseUser.photoURL,
      credits: data.credits ?? 0,
      isPaid: data.isPaid ?? false,
      plan: data.plan ?? 'free',
      role: 'role' in data && typeof data.role === 'string' ? data.role : 'user',
    });
  }, []);

  useEffect(() => {
    if (!auth) {
      setLoading(false);
      return;
    }
    const unsub = onAuthStateChanged(auth, async (firebaseUser) => {
      try {
        if (firebaseUser) {
          await hydrateUser(firebaseUser);
        } else {
          setUser(null);
        }
      } catch (error) {
        console.error('Unable to load user profile:', error);
        setUser(null);
      } finally {
        setLoading(false);
      }
    });
    return unsub;
  }, [hydrateUser]);

  // Remove the admin UI as soon as the authoritative profile role changes.
  useEffect(() => {
    if (!user?.uid) return;
    return onSnapshot(doc(requireDb(), 'users', user.uid), (snapshot) => {
      const data = snapshot.data();
      if (!data) { setUser(null); return; }
      setUser((current) => current?.uid === snapshot.id ? {
        ...current, role: data.role ?? 'user', credits: data.credits ?? 0,
        isPaid: data.isPaid ?? false, plan: data.plan ?? 'free',
      } : current);
    }, () => setUser(null));
  }, [user?.uid]);

  const signInWithGoogle = useCallback(async () => {
    const result = await signInWithPopup(requireAuth(), googleProvider);
    await hydrateUser(result.user);
    return result.user;
  }, [hydrateUser]);

  const signInWithEmail = useCallback(
    async (email: string, password: string) => {
      const result = await signInWithEmailAndPassword(requireAuth(), email, password);
      await hydrateUser(result.user);
      return result.user;
    },
    [hydrateUser]
  );

  const signUpWithEmail = useCallback(
    async (email: string, password: string) => {
      const result = await createUserWithEmailAndPassword(requireAuth(), email, password);
      await hydrateUser(result.user);
      return result.user;
    },
    [hydrateUser]
  );

  const signOut = useCallback(async () => {
    await firebaseSignOut(requireAuth());
    setUser(null);
  }, []);

  const refreshUser = useCallback(async () => {
    const firebaseUser = auth?.currentUser;
    if (firebaseUser) await hydrateUser(firebaseUser);
  }, [hydrateUser]);

  return {
    user,
    loading,
    signInWithGoogle,
    signInWithEmail,
    signUpWithEmail,
    resetPassword: (email: string) => sendPasswordResetEmail(requireAuth(), email),
    signOut,
    refreshUser,
    isAuthenticated: !!user,
  };
}
