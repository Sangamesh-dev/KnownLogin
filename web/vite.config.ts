import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  build: {
    assetsInlineLimit: 0, // the security policy refuses data: addresses
    modulePreload: { polyfill: false },
  },
});
