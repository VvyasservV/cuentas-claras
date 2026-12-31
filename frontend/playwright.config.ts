import { defineConfig, devices } from "@playwright/test";

// Necesita la app corriendo con DEMO=1 y PEY_MODO=simulado (ver README).
export default defineConfig({
  testDir: "e2e",
  timeout: 40_000,
  forbidOnly: !!process.env.CI,
  reporter: "list",
  // Los estilos cambian la marca del restaurante que usan todas: van al final para no moverles la pantalla a las demás.
  projects: [{ name: "app", testIgnore: /esencia/ }, { name: "esencia", testMatch: /esencia/, dependencies: ["app"] }],
  use: {
    ...devices["Pixel 7"],
    viewport: { width: 375, height: 667 },
    locale: "es-MX",
    baseURL: process.env.E2E_URL ?? "http://127.0.0.1:8000",
    trace: "retain-on-failure",
    launchOptions: { executablePath: process.env.E2E_CHROMIUM || undefined },
  },
});
