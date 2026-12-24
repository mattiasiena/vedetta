import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

export default defineConfig(({ mode }) => ({
  // Percorsi relativi: la cartella dist funziona anche dentro un altro sito, per esempio /vedetta/
  base: './',
  plugins: [react()],
  build: { outDir: mode === 'live' ? 'dist-live' : 'dist' },
  server: {
    host: '127.0.0.1', port: 5180, strictPort: true,
    watch: { ignored: ['**/server/**', '**/dist*/**'] },
    // Il programma che controlla la rete vera, se è acceso
    proxy: { '/api': { target: 'http://127.0.0.1:8321', ws: true } },
  },
}));
