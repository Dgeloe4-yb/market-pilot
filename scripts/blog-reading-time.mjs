import { readdirSync, readFileSync } from 'node:fs'
import { basename, join } from 'node:path'

const DEFAULT_WORDS_PER_MINUTE = 200
const ARTICLE_FILE_PATTERN = /\.jsx$/
const WORD_PATTERN = /[A-Za-z0-9]+(?:['’\-][A-Za-z0-9]+)*/g

export function countWords(text) {
  return String(text).match(WORD_PATTERN)?.length ?? 0
}

export function extractArticleText(source) {
  const article = String(source).match(/<article\b[^>]*>([\s\S]*?)<\/article>/i)?.[1] ?? ''

  return article
    .replace(/\{\/\*[\s\S]*?\*\/\}/g, ' ')
    .replace(/\{[^{}]*\}/g, ' ')
    .replace(/<[^>]+>/g, ' ')
    .replace(/&(?:[a-z]+|#\d+|#x[\da-f]+);/gi, ' ')
    .replace(/\s+/g, ' ')
    .trim()
}

export function calculateReadingMinutes(text, wordsPerMinute = DEFAULT_WORDS_PER_MINUTE) {
  return Math.max(1, Math.ceil(countWords(text) / wordsPerMinute))
}

export function formatReadingTime(minutes) {
  return `${minutes} min read`
}

export function buildBlogReadingTimes(articleDir) {
  return Object.fromEntries(
    readdirSync(articleDir)
      .filter(fileName => ARTICLE_FILE_PATTERN.test(fileName))
      .sort()
      .map(fileName => {
        const source = readFileSync(join(articleDir, fileName), 'utf8')
        const slug = basename(fileName, '.jsx')
        const minutes = calculateReadingMinutes(extractArticleText(source))
        return [slug, formatReadingTime(minutes)]
      }),
  )
}
