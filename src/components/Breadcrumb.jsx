import { Link } from 'react-router-dom'
import { useLocale } from '../i18n/LocaleContext.jsx'

const NAME_MAP = {
  solutions: 'Use cases',
  tech: 'How it works',
  faq: 'FAQ',
  blog: 'Blog',
}

/**
 * 面包屑导航 — 配合 BreadcrumbList 结构化数据使用。
 * Props:
 *   items: [{ label: string, to?: string }]
 *     最后一个 item 不带 to（当前页）
 */
export default function Breadcrumb({ items = [] }) {
  const { locale } = useLocale()
  const zh = locale === 'zh-CN'
  if (!items.length) return null

  return (
    <nav aria-label="Breadcrumb" className="mx-auto max-w-4xl px-5 pt-6 sm:px-8 sm:pt-8">
      <ol className="flex flex-wrap items-center gap-1 text-[13px] text-ink-400">
        <li>
          <Link to={zh ? '/zh' : '/'} className="transition-colors hover:text-blue-500">{zh ? '首页' : 'Home'}</Link>
        </li>
        {items.map((item, i) => {
          const isLast = i === items.length - 1
          return (
            <li key={item.label} className="flex items-center gap-1">
              <span aria-hidden className="text-ink-300">/</span>
              {isLast ? (
                <span className="text-ink-700">{item.label}</span>
              ) : (
                <Link to={item.to} className="transition-colors hover:text-blue-500">
                  {NAME_MAP[item.label.toLowerCase()] || item.label}
                </Link>
              )}
            </li>
          )
        })}
      </ol>
    </nav>
  )
}
