import { execSync } from 'child_process'
import { existsSync, rmSync, readdirSync, readFileSync, writeFileSync, statSync } from 'fs'
import { join } from 'path'

/**
 * SSG 构建包装脚本。
 *
 * 此脚本：
 * 1. 构建前删除旧 dist，防止陈旧产物冒充本次构建结果
 * 2. 运行 vite-react-ssg build，任何非零退出码都视为构建失败
 * 3. 独立清理临时目录，不让清理结果覆盖 SSG 构建状态
 * 4. 仅在 SSG 成功后规范产物元数据并验证新的 dist/index.html
 */

rmSync('dist', { recursive: true, force: true })

let buildError = null

try {
  execSync('npx vite-react-ssg build', { stdio: 'inherit' })
} catch (error) {
  buildError = error
} finally {
  try {
    rmSync('.vite-react-ssg-temp', { recursive: true, force: true })
  } catch (error) {
    console.warn(`[build] WARNING: could not clean .vite-react-ssg-temp: ${error.message}`)
  }
}

if (buildError) {
  const status = Number.isInteger(buildError.status) && buildError.status > 0
    ? buildError.status
    : 1
  console.error(`\n[build] FAILED: vite-react-ssg build exited with status ${status}`)
  process.exit(status)
}

/**
 * 规范生成 HTML 的文档级元数据。
 *
 * 背景：index.html 保留一个「无属性的静态兜底 <title>」，用于 dev/CSR 与无 JS 场景；
 * 而 vite-react-ssg 会在 <head> 顶部注入 Helmet 的 <title data-rh="true">。
 * 该框架采用「在 <head> 后插入」而非替换，故设置了 Helmet title 的页面会出现两个 <title>。
 *
 * 处理策略：
 * 1. 仅当 HTML 已存在 Helmet 注入的 data-rh title 时，移除无属性的静态兜底 title；
 * 2. 移除所有 charset 声明，并在 <head> 后立即插入唯一的 UTF-8 声明，确保它完整位于首 1024 字节内；
 * 3. vite-react-ssg 会把 Helmet 的 htmlAttributes 前置到静态 <html> 属性前，故保留第一个路由语言并删除重复 lang。
 */
const CHARSET_META = /<meta\b[^>]*\bcharset\s*=\s*["']?utf-8["']?[^>]*>/gi
const HTML_TAG = /<html\b([^>]*)>/i
const LANG_ATTRIBUTE = /(?:^|\s)lang\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))/gi
const THREE_MODULE_PRELOAD = /<link\b(?=[^>]*\brel\s*=\s*["']modulepreload["'])(?=[^>]*\bhref\s*=\s*["'][^"']*three\.module[^"']*\.js["'])[^>]*>/gi

function normalizeHtmlLanguage(html) {
  return html.replace(HTML_TAG, (tag, attributes) => {
    const languages = [...attributes.matchAll(LANG_ATTRIBUTE)]
    if (languages.length === 0) return tag

    const lang = languages[0][1] || languages[0][2] || languages[0][3]
    const remaining = attributes.replace(LANG_ATTRIBUTE, '').trim()
    return `<html lang="${lang}"${remaining ? ` ${remaining}` : ''}>`
  })
}

function normalizeHtmlDocuments(dir) {
  for (const entry of readdirSync(dir)) {
    const full = join(dir, entry)
    const st = statSync(full)
    if (st.isDirectory()) {
      normalizeHtmlDocuments(full)
    } else if (entry.endsWith('.html')) {
      const html = readFileSync(full, 'utf8')
      let cleaned = html

      // 仅当存在 Helmet 注入的 title 时才清理静态兜底，避免误删唯一 title
      if (cleaned.includes('<title data-rh')) {
        // 无属性 <title>（即兜底 title；Helmet 注入的带 data-rh 属性，不匹配）
        cleaned = cleaned.replace(/<title>([\s\S]*?)<\/title>/g, '')
      }

      // Three.js remains an explicit runtime import. SSG recursively preloads
      // dynamic route dependencies unless this hint is removed, which would
      // make constrained devices download the WebGL runtime unnecessarily.
      cleaned = cleaned.replace(THREE_MODULE_PRELOAD, '')
      cleaned = cleaned.replace(CHARSET_META, '')
      cleaned = cleaned.replace(
        /<head(?:\s[^>]*)?>/i,
        (head) => `${head}<meta charset="UTF-8">`,
      )
      cleaned = normalizeHtmlLanguage(cleaned)

      if (cleaned !== html) {
        writeFileSync(full, cleaned)
        console.log(`[build] normalized HTML metadata in ${full}`)
      }
    }
  }
}

// 验证构建产物
if (!existsSync('dist/index.html')) {
  console.error('\n[build] FAILED: dist/index.html not found')
  process.exit(1)
}

normalizeHtmlDocuments('dist')

console.log('\n[build] SUCCESS: dist/index.html generated')
