import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

export default defineConfig(({ mode }) => ({
  // Percorsi relativi: il sito online funziona anche dentro un altro, per esempio /vedetta/
  base: './',
  plugins: [react()],
  build: { outDir: mode === 'hub' ? 'dist-hub' : 'dist-live' },
  server: {
    host: '127.0.0.1', port: 5180, strictPort: true,
    watch: { ignored: ['**/server/**', '**/dist*/**'] },
    // Il programma che controlla la rete vera, se è acceso
    proxy: { '/api': { target: 'http://127.0.0.1:8321', ws: true } },
  },
}));
