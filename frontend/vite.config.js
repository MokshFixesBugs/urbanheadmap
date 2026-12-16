import { createLogger, defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

const baseLogger = createLogger()
let lastBackendOfflineWarnTs = 0

const customLogger = {
  ...baseLogger,
  error(msg, options) {
    const isProxyConnRefused =
      typeof msg === 'string' &&
      msg.includes('http proxy error:') &&
      (options?.error?.code === 'ECONNREFUSED' || msg.includes('ECONNREFUSED'))
    if (isProxyConnRefused) {
      const now = Date.now()
      if (now - lastBackendOfflineWarnTs > 10_000) {
        lastBackendOfflineWarnTs = now
        baseLogger.warn(
          'Backend API (http://127.0.0.1:5000) is not reachable yet (ECONNREFUSED). Start it with "run.bat start" or "uvicorn app.main:app --port 5000".',
          { timestamp: true }
        )
      }
      return
    }
    baseLogger.error(msg, options)
  },
}

export default defineConfig({
  customLogger,
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:5000',
        changeOrigin: true,
        configure(proxy) {
          proxy.on('error', (_err, _req, res) => {
            if (res && typeof res.writeHead === 'function' && !res.headersSent && !res.writableEnded) {
              res.writeHead(503, { 'Content-Type': 'application/json' })
              res.end(
                JSON.stringify({
                  error: 'Backend API (http://127.0.0.1:5000) is starting or offline. Start it via run.bat start or uvicorn.',
                  backend_unavailable: true,
                })
              )
            }
          })
        },
      },
    },
  },
  build: {
    rolldownOptions: {
      output: {
        codeSplitting: {
          groups: [
            { name: 'vendor-react', test: /node_modules[\\/](react|react-dom|react-router-dom)[\\/]/ },
            { name: 'vendor-leaflet', test: /node_modules[\\/](leaflet|react-leaflet)[\\/]/ },
            { name: 'vendor-recharts', test: /node_modules[\\/]recharts[\\/]/ },
            { name: 'vendor-motion', test: /node_modules[\\/]framer-motion[\\/]/ },
          ],
        },
      },
    },
  },
  test: {
    environment: 'jsdom',
    setupFiles: './src/test/setup.js',
    globals: true,
  },
})
