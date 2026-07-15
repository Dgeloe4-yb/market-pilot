function formatDate(value) {
  return new Intl.DateTimeFormat('en-US', {
    year: 'numeric',
    month: 'long',
    day: 'numeric',
    timeZone: 'UTC',
  }).format(new Date(`${value}T00:00:00Z`))
}

export default function ArticleByline({ article }) {
  const wasUpdated = article.dateModified && article.dateModified !== article.date

  return (
    <p className="mt-3 flex flex-wrap items-center gap-x-2 gap-y-1 text-[13px] text-ink-400">
      <span>By {article.author.name}</span>
      <span aria-hidden="true">·</span>
      <time dateTime={article.date}>Published {formatDate(article.date)}</time>
      {wasUpdated && (
        <>
          <span aria-hidden="true">·</span>
          <time dateTime={article.dateModified}>Updated {formatDate(article.dateModified)}</time>
        </>
      )}
      <span aria-hidden="true">·</span>
      <span>{article.readTime}</span>
    </p>
  )
}
