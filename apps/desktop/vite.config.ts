import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The desktop shell loads the built bundle from `dist/`. During development the
// Tauri window points at this dev server instead, so the port must be fixed.
export default defineConfig({
  plugins: [react()],
  clearScreen: false,
  server: {
    port: 5173,
    strictPort: true,
    host: "127.0.0.1",
  },
  envPrefix: ["VITE_", "TAURI_"],
  build: {
    target: "chrome110",
    outDir: "dist",
    sourcemap: false,
    emptyOutDir: true,
  },
});
