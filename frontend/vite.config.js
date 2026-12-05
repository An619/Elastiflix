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
