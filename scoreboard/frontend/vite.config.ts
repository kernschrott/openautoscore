import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// Port des Backends (start.sh weicht auf einen freien Port aus, wenn 8000 belegt ist)
const backend = `127.0.0.1:${process.env.BACKEND_PORT ?? 8000}`
// Port des Erkennungsdienstes (start.sh setzt BOARD_PORT, Standard wie in config.toml)
const board = `127.0.0.1:${process.env.BOARD_PORT ?? 3278}`

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      // Erkennungsdienst: /board-api/calibration/... (Kalibrierung, Vorschau) und /board-api/debug (Debug-Modus)
      '/board-api': {
        target: `http://${board}`,
        rewrite: (path) => path.replace(/^\/board-api/, '/api/v1'),
      },
      '/api': `http://${backend}`,
      '/ws': {
        target: `ws://${backend}`,
        ws: true,
      },
    },
  },
})
