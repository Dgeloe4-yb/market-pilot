import ArticleByline from '../../../components/ArticleByline.jsx'

export default function SyntheticPersonasGuide({ article }) {
  return (
    <article>
      <header className="mb-10">
        <div className="font-mono text-[12px] font-600 uppercase tracking-[0.24em] text-blue-500">Synthetic Respondents</div>
        <h1 className="mt-4 font-display text-[34px] font-800 leading-tight tracking-tight text-ink-900 sm:text-[42px]">{article.title}</h1>
        <p className="mt-4 text-[15px] leading-relaxed text-ink-500">
          Synthetic personas are model-generated approximations of how a described audience might respond. They can help researchers test hypotheses and survey logic quickly, but published evidence does not support treating them as universal replacements for real participants.
        </p>
        <ArticleByline article={article} />
      </header>

      <section className="space-y-6">
        <h2 className="font-display text-[22px] font-700 text-ink-900">What are synthetic personas?</h2>
        <p className="text-[15px] leading-relaxed text-ink-500">
          Synthetic personas are AI-generated profiles used to approximate how customer segments might respond to products, pricing, or messaging. They can be generated at low incremental cost and used repeatedly, but scale does not make the resulting answers representative of a human population.
        </p>
        <p className="text-[15px] leading-relaxed text-ink-500">
          Grounding matters. A persona tied to observed behavior and retrievable evidence has a clearer audit trail than one invented from a prompt alone. Even then, the model output remains an inference—not a direct observation of what a person said, felt, or did.
        </p>

        <h2 className="font-display text-[22px] font-700 text-ink-900">The accuracy question</h2>
        <p className="text-[15px] leading-relaxed text-ink-500">
          There is no single defensible accuracy rate for synthetic respondents. Recent evaluations find stronger alignment on stable, low-variability questions and weaker results for subjective, heterogeneous, rare, or multivariate responses. AAPOR therefore describes synthetic answers as model-based proxies and recommends transparency, calibration, and continued human validation.
        </p>
        <p className="text-[15px] leading-relaxed text-ink-500">
          Evaluation must also match the intended decision. Reproducing an aggregate answer distribution is different from predicting an individual's behavior, preserving relationships between variables, or discovering an unexpected need. A result can look plausible on one metric and still fail the business question.
        </p>

        <h2 className="font-display text-[22px] font-700 text-ink-900">Real data vs. pure generation</h2>
        <p className="text-[15px] leading-relaxed text-ink-500">
          Pure generation asks a model to invent profiles from learned patterns. Data-grounded synthesis constrains the model with observed records, retrieval, and explicit population rules. Grounding can improve traceability, but it does not eliminate sampling bias, missing populations, model bias, or confabulation. <a href="/blog/ai-hallucination-research" className="text-blue-500 hover:text-blue-400">Read more about evidence traceability in AI research.</a>
        </p>

        <h2 className="font-display text-[22px] font-700 text-ink-900">When to use synthetic research</h2>
        <p className="text-[15px] leading-relaxed text-ink-500">
          Synthetic personas can be useful for pre-field diagnostics, hypothesis generation, survey stress-testing, and exploring how assumptions affect a model's answers. They are less suited to ethnography, emotional depth interviews, rare populations, or decisions that require direct observation of lived experience. Use them to augment a research program and document their limits, not to relabel model output as human opinion.
        </p>

        <div className="mt-8 rounded-2xl border border-blue-400/20 bg-blue-500/[0.06] p-6">
          <p className="text-[14px] font-600 text-blue-300">Related reading</p>
          <ul className="mt-3 space-y-2 text-[14px] text-ink-500">
            <li><a href="/blog/ai-market-research-guide" className="text-blue-500 hover:text-blue-400">How AI Market Research Works in 2026</a></li>
            <li><a href="/blog/ai-hallucination-research" className="text-blue-500 hover:text-blue-400">AI Hallucination in Research: Why Traceability Matters</a></li>
          </ul>
        </div>
      </section>
    </article>
  )
}
