import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    open: true,
    // 本地把 /api 转发到 FastAPI 登录+产品服务（线上由 nginx 做同样的事）
    proxy: { '/api': 'http://localhost:8001' },
  },
})
