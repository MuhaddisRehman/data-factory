import preact from "@preact/preset-vite";
import { defineConfig } from "vitest/config";

// Tauri expects a fixed dev port and serves the built files from dist/.
export default defineConfig({
    plugins: [preact()],
    clearScreen: false,
    server: { port: 1420, strictPort: true, watch: { ignored: ["**/src-tauri/**"] } },
    build: { target: "es2022", sourcemap: true },
    test: { include: ["tests/**/*.test.ts"] },
});
