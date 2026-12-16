// Hace las tarjetas de título y cierre (PNG 2560x1440) con la portada de Brasa Nopal de fondo.
import { chromium } from "playwright";
import fs from "node:fs";
const fondo = "data:image/webp;base64," + fs.readFileSync("tarjetas/portada.webp").toString("base64");
const base = (cuerpo) => `<!doctype html><html><head><style>
  body{margin:0;width:1280px;height:720px;font-family:'Inter Display','Inter',sans-serif;color:#F5EFE6;overflow:hidden}
  .f{position:absolute;inset:0;background:url(${fondo}) center/cover;filter:blur(2px) saturate(1.05);transform:scale(1.04)}
  .v{position:absolute;inset:0;background:linear-gradient(180deg,rgba(28,25,23,.55),rgba(28,25,23,.86))}
  .c{position:absolute;inset:0;display:flex;flex-direction:column;justify-content:center;padding:0 110px;gap:18px}
  .k{font:600 20px Inter;letter-spacing:.18em;text-transform:uppercase;color:#E9A48F}
  h1{margin:0;font:700 96px/1 'Inter Display';letter-spacing:-.03em}
  p{margin:0;font:500 30px/1.35 Inter;max-width:900px;color:#EDE4D8}
  .chips{display:flex;gap:12px;margin-top:14px}
  .chips span{font:600 19px Inter;padding:9px 16px;border-radius:999px;background:rgba(245,239,230,.12);border:1px solid rgba(245,239,230,.25)}
  .b{width:72px;height:6px;border-radius:3px;background:#B5432A}
</style></head><body><div class="f"></div><div class="v"></div><div class="c">${cuerpo}</div></body></html>`;
const titulo = base(`<div class="k">Hackatón México 2026 · CoDi + pey</div><h1>Cuentas Claras</h1><div class="b"></div>
  <p>La mesa pide junta desde sus celulares, la cuenta se divide sola y cada quien paga lo suyo con CoDi.</p>`);
const cierre = base(`<h1>Cuentas Claras</h1><div class="b"></div>
  <p>Menú QR para restaurantes con cuenta dividida y cobro CoDi directo a la cuenta del negocio.</p>
  <div class="chips"><span>Carrito compartido</span><span>Cocina en vivo</span><span>Pago CoDi real</span><span>Personalizable</span></div>
  <p style="font-size:22px;color:#CFC4B6;margin-top:22px">github.com/VvyasservV/cuentas-claras</p>`);
const nav = await chromium.launch();
const p = await nav.newPage({ viewport: { width: 1280, height: 720 }, deviceScaleFactor: 2 });
for (const [n, html] of [["titulo", titulo], ["cierre", cierre]]) {
  await p.setContent(html, { waitUntil: "load" }); await p.waitForTimeout(300);
  await p.screenshot({ path: `tarjetas/${n}.png` });
}
await nav.close(); console.log("tarjetas listas");
