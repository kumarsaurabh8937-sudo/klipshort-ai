import { InfoPage } from '@/components/InfoPage';
export const metadata = { title: 'About | KlipShort AI' };
export default function AboutPage() {
  return <InfoPage title="About KlipShort AI">
    <p>KlipShort AI helps creators turn spoken videos into vertical clips for Reels and Shorts. Upload a complete video with audio and choose Hinglish, Hindi or English captions.</p>
    <section><h2>What the service creates</h2><p>Each accepted upload can produce up to 3 distinct clips, depending on usable speech and source length. Processing includes hook ranking, face-follow or chart-safe framing, word highlighting, voice normalization and background music ducking. Review the AI captions and clip selection before publishing.</p></section>
    <section><h2>Credits and availability</h2><p>Eligible new accounts receive 3 trial upload credits. Purchased credit packs provide a fixed number of uploads with watermark-free output. Generated files are retained for 7 days. Processing speed depends on source length and available workers.</p></section>
    {process.env.NEXT_PUBLIC_BUSINESS_NAME && <section><h2>Operator</h2><p>{process.env.NEXT_PUBLIC_BUSINESS_NAME}</p></section>}
    <section><h2>Get help</h2><p>Support, purchase terms, privacy and refund details are linked below. Paid checkout is available only after merchant activation and pricing are configured.</p></section>
  </InfoPage>;
}
