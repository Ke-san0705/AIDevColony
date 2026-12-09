import { defineConfig } from 'vite';

export default defineConfig({
  server: {
    proxy: {
      '/api': {
        target: process.env.ADC_API_ORIGIN || 'http://127.0.0.1:8765',
        // Keep the browser-facing Host so the API can verify Origin.
        changeOrigin: false,
        configure(proxy) {
          proxy.on('proxyRes', (upstream, _request, downstream) => {
            // An aborted API stream must close the browser's EventSource too.
            upstream.on('aborted', () => downstream.destroy());
          });
        },
      },
    },
  },
});
