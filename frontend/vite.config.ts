import react from "@vitejs/plugin-react";
import { readdirSync, readFileSync, writeFileSync } from "node:fs";
import { gzipSync } from "node:zlib";
import { configDefaults, defineConfig } from "vitest/config";

/** Deja una copia .gz junto a cada archivo de texto; FastAPI la entrega tal cual (app/main.py). */
const comprimir = {
  name: "comprimir",
  apply: "build" as const,
  closeBundle() {
    for (const f of readdirSync("dist", { recursive: true, encoding: "utf8" }))
      if (/\.(js|css|html|svg)$/.test(f)) writeFileSync(`dist/${f}.gz`, gzipSync(readFileSync(`dist/${f}`), { level: 9 }));
  },
};

export default defineConfig({
  plugins: [react(), comprimir],
  build: { manifest: true },
  server: {
    port: 5173,
    proxy: { "/api": { target: "http://localhost:8000", changeOrigin: false } },
  },
  test: { environment: "node", exclude: [...configDefaults.exclude, "e2e/**"] },
});
