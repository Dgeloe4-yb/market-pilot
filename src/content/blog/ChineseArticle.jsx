export default function ChineseArticle({ article }) {
  return (
    <article>
      <header className="mb-12">
        <div className="text-[12px] font-700 uppercase tracking-[0.16em] text-blue-500">{article.category}</div>
        <h1 className="mt-3 font-display text-[36px] font-800 leading-tight text-ink-900 sm:text-[48px]">{article.title}</h1>
        <p className="mt-4 text-[17px] leading-8 text-ink-500">{article.description}</p>
        <p className="mt-4 text-[13px] text-ink-400">Market Pilot 编辑团队 · {article.date} · {article.readTime}</p>
      </header>
      <div className="space-y-9">
      {article.content.map(section => (
        <section key={section.title}>
          <h2 className="font-display text-[24px] font-700 text-ink-900">{section.title}</h2>
          <p className="mt-3 text-[16px] leading-8 text-ink-600">{section.body}</p>
        </section>
      ))}
      <aside className="rounded-2xl border border-blue-100 bg-blue-50/50 p-5 text-[14px] leading-7 text-ink-600">
        本文用于介绍研究方法与选择框架，不构成对任何具体工具效果、总体代表性或业务结果的保证。重要决策请结合真人研究和独立数据验证。
      </aside>
      </div>
    </article>
  )
}
