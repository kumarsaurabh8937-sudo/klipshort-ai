import Link from 'next/link';
import { InfoPage } from '@/components/InfoPage';
export const metadata = { title: 'Payments & Refunds | KlipShort AI' };
export default function RefundPage() {
  return <InfoPage title="Payments & Refunds">
    <p>Effective December 11, 2026. Credit packs are digital services for processing videos. No physical item is shipped and no recurring subscription is created by a credit-pack purchase.</p>
    <section><h2>When credits are delivered</h2><p>The price and number of upload credits are shown before checkout. Razorpay handles payment details. Credits are added only after the server verifies a captured payment. Closing checkout, an authorization, or a bank debit notification alone does not confirm delivery. If checkout closes after payment, use Check payment status on the dashboard. A verified payment is credited once even when its confirmation is delivered more than once.</p></section>
    <section><h2>Processing failures</h2><p>A video-processing job that fails after its automatic retries refunds the credit charged for that job. This restores an upload credit to your account; it is separate from returning money to your bank. Invalid or incomplete videos rejected before a job is created do not use a credit.</p></section>
    <section><h2>Payment problems and refund requests</h2><p>For a duplicate debit, an incorrect charge, or credits missing after a successful payment, contact <Link href="/support" className="text-purple-300 underline">Support</Link> with the order ID, payment ID and approximate time. Do not include card details, OTPs or passwords. Refund eligibility is reviewed against the payment and usage records and any applicable consumer rights. We do not promise a bank-settlement date; the payment provider and your bank determine settlement timing.</p></section>
    <section><h2>Refunded credit packs</h2><p>If a payment is refunded through the provider, the associated credits are reversed. A partial refund reverses the proportional number of credits, rounded up. If those credits were already used, the balance may become negative and further uploads remain unavailable until replenished. Your legal rights are unaffected by this policy.</p></section>
  </InfoPage>;
}
