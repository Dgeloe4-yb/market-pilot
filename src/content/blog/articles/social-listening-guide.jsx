import ArticleByline from '../../../components/ArticleByline.jsx'

export default function SocialListeningGuide({ article }) {
  return (
    <article>
      <header className="mb-10">
        <div className="font-mono text-[12px] font-600 uppercase tracking-[0.24em] text-blue-500">Social Listening</div>
        <h1 className="mt-4 font-display text-[34px] font-800 leading-tight tracking-tight text-ink-900 sm:text-[42px]">{article.title}</h1>
        <p className="mt-4 text-[15px] leading-relaxed text-ink-500">
          Social media listening has evolved from simple brand-mention tracking to AI-assisted consumer intelligence. Modern tools can organize large volumes of public conversation, surface sentiment and emerging themes, and help analysts decide where deeper research is needed.
        </p>
        <ArticleByline article={article} />
      </header>

      <section className="space-y-6">
        <h2 className="font-display text-[22px] font-700 text-ink-900">What social media listening can tell you</h2>
        <p className="text-[15px] leading-relaxed text-ink-500">
          At its core, social listening captures unsolicited public conversation across selected platforms. This differs from survey data, where questions and sampling are designed in advance. Social data can reveal language and emerging topics, but platform access, demographics, algorithms, and self-selection mean it should not be treated as a representative sample by default.
        </p>
        <p className="text-[15px] leading-relaxed text-ink-500">
          Listening tools can surface brand-perception trends, competitive share of voice, recurring pain points, campaign signals, community dynamics, and unusual changes in conversation volume or sentiment. Each signal still needs context and, where decisions are consequential, validation with other data.
        </p>

        <h2 className="font-display text-[22px] font-700 text-ink-900">Platform coverage matters</h2>
        <p className="text-[15px] leading-relaxed text-ink-500">
          Different audiences use different platforms, and vendor access varies by network, geography, data type, and time period. A coverage claim should therefore name the specific source and limitation rather than imply that “the internet” is one complete dataset. Market Pilot's current product scope covers more than 20 Western and Chinese social platforms, subject to availability and the research question.
        </p>

        <h2 className="font-display text-[22px] font-700 text-ink-900">From listening to research</h2>
        <p className="text-[15px] leading-relaxed text-ink-500">
          Social listening can support structured research when records are sampled deliberately, provenance is retained, and model summaries remain linked to the underlying evidence. Market Pilot uses public social records to assemble research-specific profiles and then models responses to a defined question. Those modeled responses remain inferences and should be interpreted within the source and population limits.
        </p>

        <h2 className="font-display text-[22px] font-700 text-ink-900">Actionable use cases</h2>
        <ul className="space-y-1.5 pl-5 text-[15px] leading-relaxed text-ink-500">
          <li><strong className="text-ink-700">Product launch analysis.</strong> Track how public conversation changes after a launch and identify themes for follow-up research.</li>
          <li><strong className="text-ink-700">Competitor perception.</strong> Compare recurring praise, complaints, and language while accounting for volume and audience differences.</li>
          <li><strong className="text-ink-700">Campaign learning.</strong> Observe how messages appear in organic conversation, then validate promising hypotheses with designed research.</li>
          <li><strong className="text-ink-700">Issue detection.</strong> Flag unusual shifts for human review without treating an automated alert as a confirmed crisis.</li>
        </ul>

        <div className="mt-8 rounded-2xl border border-blue-400/20 bg-blue-500/[0.06] p-6">
          <p className="text-[14px] font-600 text-blue-300">Related reading</p>
          <ul className="mt-3 space-y-2 text-[14px] text-ink-500">
            <li><a href="/blog/ai-research-tools-compared" className="text-blue-500 hover:text-blue-400">How to Choose an AI Market Research Tool in 2026</a></li>
            <li><a href="/blog/ai-market-research-guide" className="text-blue-500 hover:text-blue-400">How AI Market Research Works in 2026</a></li>
          </ul>
        </div>
      </section>
    </article>
  )
}
