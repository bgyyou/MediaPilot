import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  test: {
    globals: true,
    environment: 'jsdom',
    include: ['**/*.{test,spec}.{js,jsx,ts,tsx}'],
    setupFiles: './vitest.setup.js',
  },
  server: {
    port: 5173,
    strictPort: true,
    proxy: {
      '/api': {
        // 必须 IPv4：Windows 上 vite 起在 [::1]:5173，但 uvicorn 只监听 127.0.0.1，
        // 不指定 IPv4 时 proxy 走 [::1]:8000 → Bad Gateway 502
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
    },
  },
})
