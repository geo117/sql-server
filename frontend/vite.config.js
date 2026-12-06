/* global process */
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// El proxy de desarrollo evita CORS: el navegador habla con Vite y Vite con el
// backend. Por defecto el servidor escucha solo en loopback; si necesitas
// probar desde otro equipo, define VITE_DEV_HOST=0.0.0.0 de forma consciente.
const BACKEND = process.env.VITE_PROXY_TARGET || 'http://localhost:8000'
const WS_BACKEND = BACKEND.replace(/^http/, 'ws')

const SECURITY_HEADERS = {
  'X-Content-Type-Options': 'nosniff',
  'X-Frame-Options': 'DENY',
  'Referrer-Policy': 'no-referrer',
  'Permissions-Policy': 'camera=(), microphone=(), geolocation=(), payment=()',
}

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    strictPort: true,
    host: process.env.VITE_DEV_HOST || '127.0.0.1',
    headers: SECURITY_HEADERS,
    proxy: {
      '/api': {
        target: BACKEND,
        changeOrigin: true,
      },
      '/ws': {
        target: WS_BACKEND,
        ws: true,
      },
    },
  },
  preview: {
    port: 4173,
    strictPort: true,
    host: process.env.VITE_DEV_HOST || '127.0.0.1',
    headers: SECURITY_HEADERS,
  },
})
