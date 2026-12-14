import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  build: {
    outDir: "dist",
    sourcemap: false,
  },
  server: {
    port: 3000,
    host: true,
  },
  preview: {
    port: 8080,
    host: true,
    // Hosts are allow-listed, not opened up. Set VITE_PREVIEW_HOST to the single
    // extra hostname a proxied environment serves the preview on; ordinary
    // local use needs nothing here and keeps Vite's default protection.
    allowedHosts: [...(process.env.VITE_PREVIEW_HOST ? [process.env.VITE_PREVIEW_HOST] : [])],
    proxy: {
      // Mirrors kubernetes/application/frontend/nginx.conf, which forwards
      // /api/ to the backend. In this environment there is no backend and no
      // Elasticsearch, so the target is a stub that answers 503 with a reason
      // instead of letting requests hang. Point PROXY_TARGET at :17700 to use
      // a real backend.
      "/api": {
        target: process.env.PROXY_TARGET || "http://127.0.0.1:17701",
        changeOrigin: true,
        secure: false,
      },
    },
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/setupTests.js"],
    css: false,
    server: {
      deps: {
        // These ship a CommonJS build and an ESM build with the same API.
        // Vite's CJS interop resolves the named imports to the namespace
        // object under jsdom, which React reports as an invalid element type.
        // Inlining forces Vitest to load the ESM build instead.
        inline: ["@elastic/react-search-ui", "@elastic/react-search-ui-views"],
      },
    },
    coverage: {
      provider: "v8",
      reporter: ["lcov", "text"],
    },
  },
});
