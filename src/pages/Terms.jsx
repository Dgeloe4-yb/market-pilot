import Seo from '../components/Seo.jsx'
import Breadcrumb from '../components/Breadcrumb.jsx'

export default function Terms() {
  return (
    <div className="relative overflow-hidden">
      <Seo
        title="Terms of Service · Market Pilot"
        description="Market Pilot terms of service — rules and guidelines for using our AI market research platform."
        canonical="https://marketpilot.worldon.ai/terms"
      />
      <Breadcrumb items={[{ label: 'Terms of Service' }]} />
      <section className="mx-auto max-w-3xl px-5 pt-8 pb-24 sm:px-8 sm:pt-10">
        <h1 className="font-display text-[32px] font-800 tracking-tight text-ink-900 sm:text-[40px]">Terms of Service</h1>
        <p className="mt-4 text-[15px] leading-relaxed text-ink-500">
          By using Market Pilot, you agree to these terms. Please read them carefully.
        </p>

        <h2 className="mt-10 font-display text-[20px] font-700 text-ink-900">Acceptable use</h2>
        <p className="mt-3 text-[15px] leading-relaxed text-ink-500">
          Market Pilot is designed for legitimate market research purposes. You agree not to use the service
          for harassment, surveillance, or any purpose that violates applicable laws or platform terms of service.
          Research is conducted using only publicly available social media data.
        </p>

        <h2 className="mt-10 font-display text-[20px] font-700 text-ink-900">Research output</h2>
        <p className="mt-3 text-[15px] leading-relaxed text-ink-500">
          Market Pilot provides AI-generated research reports based on real social media data. While we ensure
          every claim is traceable to source evidence, research outputs are provided "as is" and should be
          validated for critical business decisions. We make no guarantees about the completeness or accuracy
          of AI-synthesized insights.
        </p>

        <h2 className="mt-10 font-display text-[20px] font-700 text-ink-900">Intellectual property</h2>
        <p className="mt-3 text-[15px] leading-relaxed text-ink-500">
          You retain ownership of your research questions and the reports generated from them. Market Pilot
          retains ownership of the platform, algorithms, and respondent panel infrastructure.
        </p>

        <h2 className="mt-10 font-display text-[20px] font-700 text-ink-900">Limitation of liability</h2>
        <p className="mt-3 text-[15px] leading-relaxed text-ink-500">
          Market Pilot is provided on an "as available" basis. We are not liable for business decisions made
          based on research outputs, service interruptions, or data loss.
        </p>

        <h2 className="mt-10 font-display text-[20px] font-700 text-ink-900">Changes to terms</h2>
        <p className="mt-3 text-[15px] leading-relaxed text-ink-500">
          We may update these terms from time to time. Continued use of the service after changes constitutes
          acceptance of the new terms. For questions, contact <a href="mailto:contact@renlab.ai" className="text-blue-500 hover:text-blue-400">contact@renlab.ai</a>.
        </p>

        <p className="mt-10 text-[13px] text-ink-400">Last updated: July 2026</p>
      </section>
    </div>
  )
}
