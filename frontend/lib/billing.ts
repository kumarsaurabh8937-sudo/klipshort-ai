import { api } from './api';

export interface CreditPack { id: string; name: string; credits: number; amount: number }
export interface BillingCatalog { enabled: boolean; mode: 'test' | 'live'; packs: CreditPack[] }
export interface BillingOrder { order_id: string; key_id: string; amount: number; currency: string; credits: number; mode: 'test' | 'live' }
export interface CheckoutResult { razorpay_order_id: string; razorpay_payment_id: string; razorpay_signature: string }
export interface PaymentResult { order_id: string; status: string; credits_remaining?: number; credits_added: number; credits_purchased?: number }
export interface CheckoutOptions {
  key: string; amount: number; currency: string; name: string; description: string; order_id: string;
  prefill?: { email?: string; name?: string };
  theme?: { color: string };
  handler: (response: CheckoutResult) => void;
  modal: { ondismiss: () => void };
}
declare global {
  interface Window { Razorpay?: new (options: CheckoutOptions) => { open(): void; on(event: 'payment.failed', callback: () => void): void } }
}

export const getBillingCatalog = async () => (await api.get<BillingCatalog>('/billing/catalog')).data;
export const createPaymentOrder = async (packId: string) => (await api.post<BillingOrder>('/billing/orders', { pack_id: packId })).data;
export const verifyPayment = async (value: CheckoutResult) => (await api.post<PaymentResult>('/billing/verify', {
  order_id: value.razorpay_order_id, payment_id: value.razorpay_payment_id, signature: value.razorpay_signature,
})).data;
export const checkPayment = async (orderId: string) => (await api.get<PaymentResult>(`/billing/orders/${encodeURIComponent(orderId)}`)).data;

let scriptPromise: Promise<void> | null = null;
export function loadCheckout(): Promise<void> {
  if (window.Razorpay) return Promise.resolve();
  if (scriptPromise) return scriptPromise;
  scriptPromise = new Promise<void>((resolve, reject) => {
    const script = document.createElement('script');
    const fail = () => { script.remove(); scriptPromise = null; reject(new Error('Checkout could not load. Check your connection and retry.')); };
    const timer = window.setTimeout(fail, 20000);
    script.src = 'https://checkout.razorpay.com/v1/checkout.js';
    script.async = true;
    script.onload = () => { window.clearTimeout(timer); if (window.Razorpay) resolve(); else fail(); };
    script.onerror = () => { window.clearTimeout(timer); fail(); };
    document.head.appendChild(script);
  });
  return scriptPromise;
}
