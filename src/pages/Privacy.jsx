import Seo from '../components/Seo.jsx'
import Breadcrumb from '../components/Breadcrumb.jsx'

export default function Privacy() {
  return (
    <div className="relative overflow-hidden">
      <Seo
        title="Privacy Policy · Market Pilot"
        description="Market Pilot privacy policy — how we collect, use, and protect your data."
        canonical="https://marketpilot.worldon.ai/privacy"
      />
      <Breadcrumb items={[{ label: 'Privacy Policy' }]} />
      <section className="mx-auto max-w-3xl px-5 pt-8 pb-24 sm:px-8 sm:pt-10">
        <h1 className="font-display text-[32px] font-800 tracking-tight text-ink-900 sm:text-[40px]">Privacy Policy</h1>
        <p className="mt-4 text-[15px] leading-relaxed text-ink-500">
          Market Pilot is committed to protecting your privacy. This policy explains how we handle your data.
        </p>

        <h2 className="mt-10 font-display text-[20px] font-700 text-ink-900">Data we collect</h2>
        <ul className="mt-3 space-y-2 pl-5 text-[15px] leading-relaxed text-ink-500">
          <li><strong className="text-ink-700">Research questions and prompts</strong> — stored to generate your reports.</li>
          <li><strong className="text-ink-700">Account information</strong> — email address and authentication details.</li>
          <li><strong className="text-ink-700">Usage analytics</strong> — anonymized product usage to improve our service.</li>
        </ul>

        <h2 className="mt-10 font-display text-[20px] font-700 text-ink-900">What we do NOT collect</h2>
        <ul className="mt-3 space-y-2 pl-5 text-[15px] leading-relaxed text-ink-500">
          <li>Private messages, closed groups, or paywalled content from social platforms.</li>
          <li>Personal identifiers from social media posts (handles, phone numbers, etc. are masked).</li>
          <li>Your research reports are only accessible to you and are never used to train models.</li>
        </ul>

        <h2 className="mt-10 font-display text-[20px] font-700 text-ink-900">Data retention and deletion</h2>
        <p className="mt-3 text-[15px] leading-relaxed text-ink-500">
          You can delete your account and all associated data at any time from your account settings.
          Upon deletion, all research data and reports are permanently removed within 30 days.
        </p>

        <h2 className="mt-10 font-display text-[20px] font-700 text-ink-900">Contact</h2>
        <p className="mt-3 text-[15px] leading-relaxed text-ink-500">
          For privacy-related inquiries, contact us at <a href="mailto:contact@renlab.ai" className="text-blue-500 hover:text-blue-400">contact@renlab.ai</a>.
        </p>

        <p className="mt-10 text-[13px] text-ink-400">Last updated: July 2026</p>
      </section>
    </div>
  )
}
