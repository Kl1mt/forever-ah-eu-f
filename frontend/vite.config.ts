/// <reference types="vitest/config" />
import { fileURLToPath } from 'node:url'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// Dev and preview proxy /api and /icons to the API (`fah api`, port 8000; start it with
// SERVE_ICONS=true for icons). In production Caddy does both (deploy/Caddyfile).
const backend = process.env.FAH_API_URL ?? 'http://127.0.0.1:8000'
// Keep the Host header: the API compares it with Origin on state-changing requests (CSRF
// check, spec 10), as Caddy does by default.
const target = { target: backend, changeOrigin: false }
const proxy = { '/api': target, '/icons': target }

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
  server: { proxy },
  preview: { proxy },
  build: {
    chunkSizeWarningLimit: 1200,
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (id.includes('node_modules/echarts') || id.includes('node_modules/zrender')) return 'echarts'
          return undefined
        },
      },
    },
  },
  test: { environment: 'jsdom', include: ['src/**/*.test.{ts,tsx}'] },
})
