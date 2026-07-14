import ArticleByline from '../../../components/ArticleByline.jsx'

export default function AiHallucinationResearch({ article }) {
  return (
    <article>
      <header className="mb-10">
        <div className="font-mono text-[12px] font-600 uppercase tracking-[0.24em] text-blue-500">Research Quality</div>
        <h1 className="mt-4 font-display text-[34px] font-800 leading-tight tracking-tight text-ink-900 sm:text-[42px]">{article.title}</h1>
        <p className="mt-4 text-[15px] leading-relaxed text-ink-500">
          AI tools can generate confident-sounding research quickly. Without evidence traceability, however, a polished answer can hide whether the underlying data supports the conclusion, contradicts it, or never existed.
        </p>
        <ArticleByline article={article} />
      </header>

      <section className="space-y-6">
        <h2 className="font-display text-[22px] font-700 text-ink-900">The hallucination problem in market research</h2>
        <p className="text-[15px] leading-relaxed text-ink-500">
          NIST uses the term <em>confabulation</em> for confidently presented generated content that is false or inconsistent with the evidence. In market research, the failure can appear as invented consumer opinions, fabricated trend data, or conclusions that cannot be traced to an observed source. The rate is not a fixed percentage; it changes with the model, task, prompt, retrieval context, and evaluation method.
        </p>

        <h2 className="font-display text-[22px] font-700 text-ink-900">The cost of untraceable research</h2>
        <p className="text-[15px] leading-relaxed text-ink-500">
          A product, pricing, or positioning decision based on fabricated evidence can misdirect development and marketing resources. The operational risk grows when a fluent summary circulates without source records, because reviewers cannot distinguish an observed pattern from a model's unsupported completion.
        </p>

        <h2 className="font-display text-[22px] font-700 text-ink-900">How traceability helps</h2>
        <p className="text-[15px] leading-relaxed text-ink-500">
          Traceability means a report claim can be followed through the analysis to the records that support it. In Market Pilot, the intended chain is report claim → aggregated attitude → respondent profile → source social evidence. This does not guarantee that every inference is correct, but it makes the basis of the inference inspectable.
        </p>
        <p className="text-[15px] leading-relaxed text-ink-500">
          <a href="/blog/ai-market-research-guide" className="text-blue-500 hover:text-blue-400">Market Pilot also uses “NA discipline”</a>: when evidence is insufficient, the system marks a field as NA (Not Available) rather than filling the gap. This is designed to expose uncertainty and make report claims easier to audit.
        </p>

        <h2 className="font-display text-[22px] font-700 text-ink-900">Questions to ask any AI research vendor</h2>
        <ol className="space-y-1.5 pl-5 text-[15px] leading-relaxed text-ink-500">
          <li><strong className="text-ink-700">Where does the data come from?</strong> Can I inspect the original records behind an insight?</li>
          <li><strong className="text-ink-700">What happens when evidence is missing?</strong> Does the system expose the gap or generate a likely answer?</li>
          <li><strong className="text-ink-700">How is validity evaluated?</strong> Which benchmark, population, task, and error metric are used?</li>
          <li><strong className="text-ink-700">Can the process be audited?</strong> Are collection, transformation, model, and review steps documented?</li>
          <li><strong className="text-ink-700">What is human versus generated?</strong> Does the output clearly distinguish observed data, inference, and model-generated text?</li>
        </ol>

        <div className="mt-8 rounded-2xl border border-blue-400/20 bg-blue-500/[0.06] p-6">
          <p className="text-[14px] font-600 text-blue-300">Related reading</p>
          <ul className="mt-3 space-y-2 text-[14px] text-ink-500">
            <li><a href="/blog/ai-market-research-guide" className="text-blue-500 hover:text-blue-400">How AI Market Research Works in 2026</a></li>
            <li><a href="/blog/synthetic-personas-guide" className="text-blue-500 hover:text-blue-400">Synthetic Personas in Research: Uses, Limits, and Validation</a></li>
          </ul>
        </div>
      </section>
    </article>
  )
}
