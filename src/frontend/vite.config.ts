import path from "node:path";
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { tanstackRouter } from "@tanstack/router-plugin/vite";

export default defineConfig({
  plugins: [
    // See ./tsr.config.json for the router generator settings.
    tanstackRouter(),
    react(),
  ],
  server: {
    host: "0.0.0.0",
    port: 3000,
    strictPort: true,
  },
  preview: {
    host: "0.0.0.0",
    port: 3000,
    strictPort: true,
  },
  resolve: {
    alias: {
      "@": path.resolve(import.meta.dirname, "./src"),
    },
  },
  // Only these build-time variables reach the client code (import.meta.env).
  envPrefix: ["NEXT_PUBLIC_"],
  build: {
    outDir: "dist",
    // Not the default "assets": public/assets holds unhashed files (logos,
    // icons), and Caddy caches this directory as immutable.
    assetsDir: "bundle",
    sourcemap: false,
  },
});
