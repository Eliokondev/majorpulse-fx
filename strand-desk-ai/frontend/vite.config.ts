import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { VitePWA } from "vite-plugin-pwa";

// Icons are inline SVG data URIs so a build can never fail on a missing image file.
const iconSvg = (bg: string) =>
  "data:image/svg+xml," +
  encodeURIComponent(
    `<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 512 512'><rect width='512' height='512' rx='${bg === "maskable" ? 0 : 96}' fill='#090d16'/>` +
      "<path d='M112 352 L208 240 L272 296 L400 144' stroke='#34d399' stroke-width='44' fill='none' stroke-linecap='round' stroke-linejoin='round'/>" +
      "<circle cx='400' cy='144' r='28' fill='#fbbf24'/></svg>",
  );

export default defineConfig({
  plugins: [
    react(),
    VitePWA({
      registerType: "autoUpdate",
      injectRegister: "auto",
      manifest: {
        name: "STRAND DESK AI",
        short_name: "STRAND DESK",
        description: "Validated quantitative signal terminal with an immutable SHA-256 ledger",
        display: "standalone",
        start_url: "/",
        scope: "/",
        background_color: "#090d16",
        theme_color: "#090d16",
        icons: [
          { src: iconSvg("any"), sizes: "any", type: "image/svg+xml", purpose: "any" },
          { src: iconSvg("maskable"), sizes: "any", type: "image/svg+xml", purpose: "maskable" },
        ],
      },
      workbox: {
        maximumFileSizeToCacheInBytes: 6 * 1024 * 1024,
        globPatterns: ["**/*.{js,css,html,svg,webmanifest}"],
        navigateFallbackDenylist: [/^\/api\//],
        runtimeCaching: [
          {
            urlPattern: ({ url }) => url.pathname.startsWith("/api/") && url.pathname !== "/api/stream",
            handler: "NetworkFirst",
            options: { cacheName: "strand-api", networkTimeoutSeconds: 6, expiration: { maxEntries: 120, maxAgeSeconds: 86400 } },
          },
        ],
      },
    }),
  ],
  server: { port: 5173, proxy: { "/api": { target: "http://127.0.0.1:8000", changeOrigin: true } } },
  preview: { port: 5173, proxy: { "/api": { target: "http://127.0.0.1:8000", changeOrigin: true } } },
  build: { chunkSizeWarningLimit: 2500, target: "es2020" },
});
