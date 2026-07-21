import { defineConfig } from 'vite'
import { fileURLToPath, URL } from 'node:url'
import { join } from 'node:path'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { buildBlogReadingTimes } from './scripts/blog-reading-time.mjs'

const BLOG_READING_TIMES_ID = 'virtual:blog-reading-times'
const RESOLVED_BLOG_READING_TIMES_ID = `\0${BLOG_READING_TIMES_ID}`
const articleDir = fileURLToPath(new URL('./src/content/blog/articles', import.meta.url))

function blogReadingTimesPlugin() {
  return {
    name: 'blog-reading-times',
    resolveId(id) {
      if (id === BLOG_READING_TIMES_ID) return RESOLVED_BLOG_READING_TIMES_ID
    },
    load(id) {
      if (id !== RESOLVED_BLOG_READING_TIMES_ID) return

      const readingTimes = buildBlogReadingTimes(articleDir)
      for (const slug of Object.keys(readingTimes)) {
        this.addWatchFile(join(articleDir, `${slug}.jsx`))
      }

      return `export default ${JSON.stringify(readingTimes)}`
    },
  }
}

export default defineConfig({
  plugins: [blogReadingTimesPlugin(), react(), tailwindcss()],
  resolve: {
    alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) },
  },
  build: {
    target: 'es2020',
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (id.includes('node_modules/framer-motion')) return 'framer-motion'
          if (id.includes('node_modules/react/') || id.includes('node_modules/react-dom/') || id.includes('node_modules/react-router')) return 'vendor'
        },
      },
    },
  },
  server: {
    port: 5173,
    open: true,
    proxy: { '/api': 'http://localhost:8001' },
  },
  ssgOptions: {
    entry: 'src/main.jsx',
    includedRoutes: (paths) => {
      const pages = new Set([
        '/', '/solutions', '/tech', '/faq', '/blog', '/privacy', '/terms',
        '/404',
        '/blog/ai-market-research-guide',
        '/blog/ai-research-tools-compared',
        '/blog/synthetic-personas-guide',
        '/blog/social-listening-guide',
        '/blog/ai-hallucination-research',
        '/zh', '/zh/solutions', '/zh/tech', '/zh/faq', '/zh/blog', '/zh/privacy', '/zh/terms',
        '/zh/404',
        '/zh/blog/ai-market-research-guide',
        '/zh/blog/ai-research-tools-compared',
        '/zh/blog/synthetic-personas-guide',
        '/zh/blog/social-listening-guide',
        '/zh/blog/ai-hallucination-research',
      ])
      return paths.filter(p => pages.has(p) || pages.has('/' + p))
    },
    formatting: 'none',
    mock: true,
  },
})
