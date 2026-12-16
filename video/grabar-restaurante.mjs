// Graba el lado del restaurante (panel del dueño, cocina y mesero) a 1280x720.
// Necesita una mesa con una ronda enviada (la deja grabar-comensales.mjs con HASTA=ronda).
// Uso: BASE=http://localhost:8020 CLAVE_DUENO=… CLAVE_COCINA=… CLAVE_MESERO=… node grabar-restaurante.mjs
import { chromium } from "playwright";
import fs from "node:fs";

const BASE = process.env.BASE || "http://localhost:8020";
const CLAVES = { dueno: process.env.CLAVE_DUENO, cocina: process.env.CLAVE_COCINA, mesero: process.env.CLAVE_MESERO };
const SALIDA = "toma-restaurante";
const W = 1280, H = 720;
const t0 = Date.now();
const marcas = [];
const marca = (n, nota = "") => { marcas.push({ n, s: +((Date.now() - t0) / 1000).toFixed(2), nota }); console.log(`[${((Date.now() - t0) / 1000).toFixed(1)}s] ${n} ${nota}`); };
const pausa = (ms) => new Promise((r) => setTimeout(r, ms));
fs.rmSync(SALIDA, { recursive: true, force: true }); fs.mkdirSync(SALIDA, { recursive: true });

const nav = await chromium.launch({ headless: process.env.HEADLESS === "1", slowMo: 60 });
const ctx = await nav.newContext({ viewport: { width: W, height: H }, locale: "es-MX", recordVideo: { dir: SALIDA, size: { width: W, height: H } } });
await ctx.addInitScript(() => {
  // puntero visible
  addEventListener("DOMContentLoaded", () => {
    const c = document.createElement("div");
    Object.assign(c.style, { position: "fixed", width: "22px", height: "22px", borderRadius: "50%", background: "rgba(181,67,42,.35)", border: "2px solid #B5432A",
      zIndex: 999999, pointerEvents: "none", left: "-40px", top: "-40px", transform: "translate(-50%,-50%)", transition: "left .25s ease-out, top .25s ease-out, scale .15s" });
    document.documentElement.appendChild(c);
    addEventListener("mousemove", (e) => { c.style.left = e.clientX + "px"; c.style.top = e.clientY + "px"; }, true);
    addEventListener("mousedown", () => { c.style.scale = "0.7"; }, true);
    addEventListener("mouseup", () => { c.style.scale = "1"; }, true);
  });
});
const page = await ctx.newPage();
marca("inicio");

async function entrar(rol) {
  await ctx.clearCookies();
  const r = await page.request.post(BASE + "/api/auth/login", { data: { email: `${rol}@demo.local`, password: CLAVES[rol] } });
  if (!r.ok()) throw new Error(`No pude entrar como ${rol}: ${r.status()}`);
}
async function tocar(loc) { await loc.scrollIntoViewIfNeeded(); await loc.hover(); await pausa(350); await loc.click(); }
async function bajar(px, pasos = 12) { for (let i = 0; i < pasos; i++) { await page.mouse.wheel(0, px / pasos); await pausa(80); } }

// 1. Panel del dueño: personalización
await entrar("dueno");
await page.goto(BASE + "/negocio/panel/marca", { waitUntil: "networkidle" });
await pausa(1500);
marca("panel_marca", "El dueño personaliza su menú: colores, letras, fondo, fotos y animaciones");
await page.mouse.move(400, 300);
await bajar(700); await pausa(1200);
await bajar(900); await pausa(1200);
await bajar(900); await pausa(1200);
await page.evaluate(() => scrollTo({ top: 0, behavior: "smooth" })); await pausa(1000);
marca("panel_menu", "Arma su menú con fotos, precios y platillos agotados");
await tocar(page.getByRole("link", { name: "Menú" }));
await pausa(1800); await bajar(800); await pausa(1500);
marca("panel_mesas", "Cada mesa tiene su QR para imprimir y pegar");
await tocar(page.getByRole("link", { name: "Mesas y QR" }));
await pausa(3000);

// 2. Cocina
await entrar("cocina");
await page.goto(BASE + "/negocio/cocina", { waitUntil: "networkidle" });
await pausa(1500);
marca("cocina", "La ronda de la mesa llega sola a la pantalla de cocina");
await pausa(2000);
await tocar(page.getByRole("button", { name: "Empezar" }).first());
await pausa(2000);
marca("cocina_listo", "Cocina la avanza y el mesero y los comensales ven el estado en vivo");
await tocar(page.getByRole("button", { name: "Listo" }).first());
await pausa(2500);

// 3. Mesero
await entrar("mesero");
await page.goto(BASE + "/negocio/mesas", { waitUntil: "networkidle" });
await pausa(1500);
marca("mesero", "El mesero ve todas sus mesas y cuánto falta por cobrar");
await pausa(1500);
await tocar(page.locator("button.mesa-tarjeta", { hasText: new RegExp("^\\s*" + (process.env.MESA_NUM || "1") + "(?!\\d)") }).first());
await pausa(2000);
const entregar = page.getByRole("button", { name: "Marcar como entregada" });
if (await entregar.count()) { await tocar(entregar); await pausa(1500); }
marca("mesero_cobra", "También cobra en efectivo o terminal: todo cae en la misma cuenta");
const det = page.locator("aside.detalle-mesa");
await det.locator("select").first().selectOption({ label: "Luis" });
await pausa(800);
await tocar(det.getByRole("button", { name: "Efectivo" }));
await tocar(det.getByRole("button", { name: "Registrar cobro" }));
await pausa(2200);
await det.locator("select").first().selectOption({ label: "Ana" });
await pausa(600);
await tocar(det.getByRole("button", { name: "Todo", exact: true }));
await tocar(det.getByRole("button", { name: "Registrar cobro" }));
await pausa(2200);
marca("mesero_cierra", "Con la cuenta en cero, la mesa se cierra");
await tocar(det.getByRole("button", { name: "Cerrar mesa" }));
await pausa(2500);
marca("fin_mesero");

// 4. Pagos del dueño
await entrar("dueno");
await page.goto(BASE + "/negocio/panel/pagos", { waitUntil: "networkidle" });
await pausa(1500);
marca("pagos", "El dueño concilia cada cobro: CoDi, efectivo y terminal, con propinas aparte");
await page.mouse.move(640, 360);
await bajar(500); await pausa(3500);
marca("fin");

await ctx.close(); await nav.close();
const f = fs.readdirSync(SALIDA).find((f) => f.endsWith(".webm"));
fs.renameSync(`${SALIDA}/${f}`, `${SALIDA}/restaurante.webm`);
fs.writeFileSync(`${SALIDA}/marcas.json`, JSON.stringify({ base: BASE, marcas }, null, 2));
console.log("Listo:", `${SALIDA}/restaurante.webm`);
