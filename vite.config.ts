import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  base: '/guitar/',
  plugins: [react()],
  server: {
    host: '::',
    port: 5179,
    strictPort: true,
    allowedHosts: true,
  },
});
